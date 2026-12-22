#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stage opt-in host import checks after enable-exe.py."""
from pathlib import Path
import sys


def stage(work):
    root = work / 'tree/rattle'
    if (root/'../.git').exists() or root.resolve() != root or str(root) not in (work/'tree.crates').read_text():
        raise SystemExit('expected an isolated, repathed archive')
    if (root/'build/compiler/cli/source-hash/src/lib.rt').exists():
        raise SystemExit('stage before generating compiler_source')
    src = root/'compiler'
    if not (src/'backend/codegen/src/native.rt').is_file():
        raise SystemExit('stage M6-native first')
    files = {}

    def patch(name, old, new):
        path = src/name
        if path.resolve() != path:
            raise SystemExit(f'unexpected symlink: {path}')
        text = files.get(path, path.read_text())
        if text.count(old) != 1:
            raise SystemExit(f'expected one occurrence of {old!r} in {path}')
        files[path] = text.replace(old, new)

    args = 'cli/src/arguments.rt'
    patch(args, '  --native-object FILE', '''  --check-imports       with --executable, require imports available in this Mac's libSystem
  --native-object FILE''')
    patch(args, 'pub writes_executable: bool,', '''pub writes_executable: bool,
    pub checks_imports: bool,''')
    patch(args, 'writes_executable: false,', '''writes_executable: false,
            checks_imports: false,''')
    patch(args, 'arguments.writes_executable = true;', '''arguments.writes_executable = true;
            } else if word.as_str() == "--check-imports" {
                arguments.checks_imports = true;''')
    patch(args, '        if !self.native_objects.is_empty() && !self.writes_executable {',
          '''        if self.checks_imports && !self.writes_executable {
            return Err(String::from("error: `--check-imports` needs `--executable`"));
        }
        if !self.native_objects.is_empty() && !self.writes_executable {''')
    patch('cli/src/steps.rt', 'pool, arguments.is_whole_program)',
          'pool, arguments.is_whole_program, arguments.checks_imports)')
    link = 'backend/link/src/'
    lib = link+'lib.rt'
    patch(lib, 'link_macho_checked(inputs, identifier, pool, false)',
          'link_macho_checked(inputs, identifier, pool, false, false)')
    patch(lib, 'require_runtime: bool,', 'require_runtime: bool, check_imports: bool,')
    patch(lib, 'pool, require_runtime)', 'pool, require_runtime, check_imports)')
    patch(link+'macho.rt', 'mod reader;', 'mod imports;\nmod reader;')
    exe = link+'macho/executable.rt'
    patch(exe, 'require_runtime: bool,', 'require_runtime: bool,\n    check_imports: bool,')
    patch(exe, '    let resolutions = resolutions_of(', '''    if check_imports {
        super::imports::check(imports.as_slice(), is_weak.as_slice())?;
    }
    let resolutions = resolutions_of(''')
    for name, content in [('imports.rs', DISPATCH), ('imports/host.rt', HOST)]:
        path = src/link/'macho'/name
        if path.resolve() != path or path.exists():
            raise SystemExit(f'unexpected destination: {path}')
        files[path] = content
    for path, content in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)


DISPATCH = '''// SPDX-License-Identifier: Apache-2.0
#[cfg(target_os = "macos")]
mod host;
#[cfg(target_os = "macos")]
pub(crate) use host::check;

#[cfg(not(target_os = "macos"))]
#[partial]
pub(crate) fn check(_imports: &[Vec<u8>], _is_weak: &[bool]) -> Result<(), String> {
    Err(String::from("--check-imports needs a compiler running on macOS"))
}
'''

HOST = r'''// SPDX-License-Identifier: Apache-2.0
// Only the image already loaded by the native compiler. Never search the
// whole process or open a library supplied by a Mach-O input.
unsafe extern "C" {
    #[partial]
    #[link_name = "dlopen"]
    fn open_system(path: *const u8, flags: i32) -> *mut u8;
    #[partial]
    #[link_name = "dlsym"]
    fn lookup(handle: *mut u8, name: *const u8) -> *mut u8;
    #[partial]
    #[link_name = "dlclose"]
    fn close_system(handle: *mut u8) -> i32;
}

#[partial]
pub(crate) fn check(imports: &[Vec<u8>], is_weak: &[bool]) -> Result<(), String> {
    // Darwin RTLD_FIRST | RTLD_NOLOAD | RTLD_LOCAL | RTLD_LAZY.
    let path: &[u8] = b"/usr/lib/libSystem.B.dylib\0";
    let handle = unsafe { open_system(path.as_ptr(), 0x115) };
    if handle.is_null() {
        return Err(String::from("cannot inspect this Mac's libSystem"));
    }
    let result = check_loaded(handle, imports, is_weak);
    let status = unsafe { close_system(handle) };
    if status != 0 {
        return Err(String::from("cannot release libSystem handle"));
    }
    result
}

#[partial]
fn check_loaded(handle: *mut u8, imports: &[Vec<u8>], is_weak: &[bool]) -> Result<(), String> {
    for index in 0..imports.len() {
        // The program may run without it.
        if is_weak[index] {
            continue;
        }
        // Names come from the reader's NUL-delimited string table. Darwin
        // dlsym expects the C spelling, without the first Mach-O underscore.
        let name = imports[index].as_slice();
        if name.len() < 2 || name[0] != b'_' {
            return Err(String::from("unsupported Mach-O import spelling"));
        }
        let mut key = name[1..].to_vec();
        key.push(0);
        if unsafe { lookup(handle, key.as_ptr()) }.is_null() {
            let label = super::super::reader::text(name);
            return Err(format!("unresolved Mach-O import {}: supply its definition via --native-object", label));
        }
    }
    Ok(())
}
'''


if __name__ == '__main__':
    stage(Path(sys.argv[1]).resolve())
