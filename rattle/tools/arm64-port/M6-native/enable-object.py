#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stage unproved per-crate ARM64 O3 objects after M6-native/enable-exe.py."""
from pathlib import Path
import sys


def stage(work):
    root = work / 'tree/rattle'
    if (root/'../.git').exists() or root.resolve() != root or str(root) not in (work/'tree.crates').read_text():
        raise SystemExit('expected an isolated, repathed archive')
    if (root/'build/compiler/cli/source-hash/src/lib.rt').exists():
        raise SystemExit('stage before generating compiler_source')
    src = root/'compiler'
    changes = {}

    def patch(name, old, new, count=1):
        path = src/name
        if path.resolve() != path:
            raise SystemExit(f'unexpected symlink: {path}')
        text = changes.get(path, path.read_text())
        if text.count(old) != count:
            raise SystemExit(f'expected {count} occurrence(s) of {old!r} in {path}')
        changes[path] = text.replace(old, new)

    args = 'cli/src/arguments.rt'
    patch(args, 'options of link or experimental build --unproved -O3 --whole-program for aarch64-macos:',
          '''experimental object -O3 for aarch64-macos takes per-crate bodies and allows fallback.

options of link or experimental build --unproved -O3 --whole-program for aarch64-macos:''')
    patch(args, '// O3 still selects x64 instructions, including for individual objects.',
          '// Only staged unproved build and per-crate object modes select ARM64.')
    patch(args, '''&& !(matches!(self.step, Step::Build) && self.is_whole_program
                && self.profile.is_none() && !self.refuses_fallback)''',
          '''&& !(((matches!(self.step, Step::Build) && self.is_whole_program)
                || (matches!(self.step, Step::Object) && !self.is_whole_program))
                && self.profile.is_none() && !self.refuses_fallback)''')

    # Use the existing rewrites, retries and declaration checks, without
    # requesting x86 O3 workers. Empty workers give each_crate ARM64 baseline.
    patch('cli/rattle/src/bodies.rt', '    let mut workers = config::workers(arguments, config, pool)?;',
          '''    if arguments.target == resolve::BuildTarget::Arm64Macos && matches!(arguments.level(), Level::O3) {
        let result = objects::compile_mac(
            arguments.crate_name, &crates, config.keeping_atomics(), arguments.limits, pool,
        );
        return accepted(arguments, result);
    }
    let mut workers = config::workers(arguments, config, pool)?;''')
    objects = 'backend/build/objects/src/lib.rt'
    patch(objects, 'optimize::compile(crate_id, crates, optimizer.budget, limits, workers, pool)',
          'optimize::compile(crate_id, crates, optimizer.budget, limits, workers, pool, false)')
    patch(objects, 'pub fn compile(\n', '''pub fn compile_mac(
    crate_name: &str,
    crates: &[Bodies],
    config: Config,
    limits: CompilationConfig,
    pool: &Pool,
) -> Result<Compiled, BuildError> {
    let optimizer = config.optimizer().ok_or(BuildError::NoMain)?;
    let mut workers = Vec::new();
    optimize::compile(ItemId::root(crate_name), crates, optimizer.budget, limits, &mut workers, pool, true)
}

pub fn compile(
''')
    optimize = 'backend/build/objects/src/optimize.rt'
    patch(optimize, '    pool: &Pool,\n', '    pool: &Pool,\n    native_mac: bool,\n', 3)
    patch(optimize, 'limits, workers, pool)', 'limits, workers, pool, native_mac)', 4)
    patch(optimize, '''    Ok(Compiled {
        object: object_of(
            &pieces,
            &to_declare(&pieces, rewrite.exposed(), crates),
            own,
            below,
            limits,
        )?,''', '''    let object = object_of(
        &pieces,
        &to_declare(&pieces, rewrite.exposed(), crates),
        own,
        below,
        limits,
    )?;
    let object = if native_mac {
        codegen::select_mac_object(&pieces, &object, limits)
    } else {
        object
    };
    Ok(Compiled {
        object,''')

    # Do not mutate a Piece. Select only the final unproved object's surviving
    # definitions and keep the declarations, thunks, imports and copy recipes.
    patch('backend/codegen/src/lib.rt', 'mod native;', 'mod native;\npub use native::select_mac_object;')
    patch('backend/codegen/src/native.rt', '    let mut positions = HashMap::new();',
          '''    let mut units = Vec::new();
    for unit in crates {
        units.push(unit);
    }
    replace_units(&units, defs, limits)
}

pub fn select_mac_object(
    pieces: &[crate::Piece], original: &object::Object, limits: limits::CompilationConfig,
) -> object::Object {
    let mut units = Vec::new();
    for piece in pieces {
        units.push(piece.unit());
    }
    let mut definitions = Vec::new();
    for batch in original.batches() {
        for def in batch.definitions() {
            definitions.push(def.clone());
        }
    }
    replace_units(&units, &mut definitions, limits);
    object::Object::new(definitions, original.imports().to_vec())
}

fn replace_units(crates: &[&crate::Unit], defs: &mut [Definition], limits: limits::CompilationConfig) -> usize {
    let mut positions = HashMap::new();''')
    patch('backend/codegen/src/native.rt', 'for unit in crates {\n        for named', 'for &unit in crates {\n        for named')
    for path, text in changes.items():
        path.write_text(text)


if __name__ == '__main__':
    stage(Path(sys.argv[1]).resolve())
