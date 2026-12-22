# SPDX-License-Identifier: Apache-2.0
"""Exercise checked-in .rt object codecs using Rust and local byte buffers."""
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).resolve().parent


def block(source, prefix):
    start = source.index(prefix)
    return source[start:source.index('\n}', start) + 2]


def harness(root, names, widths):
    objects = root / 'compiler/backend/object/src'
    rel = (objects / 'relocation.rt').read_text()
    sym = (objects / 'symbol.rt').read_text()
    primitive = (root / 'compiler/encoding/src/lib.rt').read_text()
    chunks = []
    for name, source in [('Field', rel), ('Symbol', sym), ('Runtime', sym), ('Marker', sym)]:
        chunks.append('#[derive(Clone, Copy, PartialEq, Eq, Debug)]\n' + block(source, f'pub enum {name} {{'))
    chunks.append('#[derive(Clone, Copy, PartialEq, Eq, Debug)]\n' + block(rel, 'pub struct Relocation<Target>'))
    getters = rel[rel.index('impl<Target: Copy> Relocation<Target>'):rel.index('    #[inline]\n    pub fn end')]
    chunks.append(re.sub(r'(?m)^ +ensures .*\n', '', getters) + '}')
    for source, types in [(primitive, ['u8', 'u32', 'u64', 'ItemId']),
                          (sym, ['Symbol', 'Runtime', 'Marker']), (rel, ['Field', 'Relocation<Symbol>'])]:
        for ty in types:
            body = block(source, 'impl Encode for ' + ty + ' {')
            chunks.append(re.sub(r'(?m)^ +ghost format = .*\n', '', body))
    cases = []
    for tag, name in enumerate(names):
        if tag in widths:
            values = '0..=255u8' if widths[tag] == 8 else '[0u32, 1, 254, 255, 256, 0x12345678, u32::MAX]'
            cases.append(f'''for n in {values} {{
                let mut bytes = vec![{tag}];
                bytes.extend_from_slice(&n.to_le_bytes());
                check(Field::{name}(n), &bytes);
            }}''')
        else:
            cases.append(f'check(Field::{name}, &[{tag}]);')
    text = (HERE / 'Harness.rs').read_text()
    return text.replace('// CODECS', '\n'.join(chunks)).replace('// CASES', '\n'.join(cases))


def run(work, root, names, widths):
    source = work / 'probe.rs'
    source.write_text(harness(root, names, widths))
    exe = work / 'probe'
    subprocess.run(['rustc', '--edition=2021', source, '-o', exe], check=True)
    subprocess.run([exe], check=True)
