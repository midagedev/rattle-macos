# SPDX-License-Identifier: Apache-2.0
"""Check the staged ARM64 address multiply-to-shift rule against its predecessor."""
import argparse
from pathlib import Path
import runpy
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
CORE = HERE.parent/'M6-stride/core.rt'
LIB = runpy.run_path(str(HERE.parent/'M6-bool/check.py'))
POWERS = tuple(1 << k for k in range(1, 8))
SIZES = POWERS + (3, 24, 256)


def fixture(path):
    leaves, cases = [], []
    for n in SIZES:
        row = f'[u8; {n}]'
        array = f'[{row}; 3]'
        leaves.extend([
            f'fn array{n}(x: &{array}, i: usize) -> u8 {{ x[i][0] }}',
            f'fn slice{n}(x: &[{row}], i: usize) -> u8 {{ x[i][0] }}',
            f'fn store{n}(x: &mut {array}, i: usize, v: u8) {{ x[i][0] = v; }}',
        ])
        code = len(leaves)
        cases.extend([
            f'let mut x{n}: {array} = [[11; {n}], [22; {n}], [33; {n}]];',
            f'if array{n}(&x{n}, 1) != 22 {{ return {code-2}; }}',
            f'if slice{n}(&x{n}, 2) != 33 {{ return {code-1}; }}',
            f'store{n}(&mut x{n}, 1, 255);',
            f'if array{n}(&x{n}, 1) != 255 || array{n}(&x{n}, 0) != 11 '
            f'|| array{n}(&x{n}, 2) != 33 {{ return {code}; }}',
        ])
    path.write_text(''.join('#[inline(never)]\n'+s+'\n' for s in leaves)
                    + 'fn main() -> u8 {\n'+'\n'.join(cases)+'\n42\n}\n')


def build(compiler, work, source, mode):
    def step(action, output, *args, crate='app'):
        subprocess.run([compiler, action, '--target', 'aarch64-macos', '--threads', '1',
                        '--library-crates', 'core', '--crate-name', crate, '--output', output,
                        *args], cwd=work, timeout=90, check=True)

    obj = work/(mode+'.o')
    if mode == 'object':
        step('interface', 'core.rti', '--codegen-output', 'core.rtc', CORE, crate='core')
        step('bodies', 'core.rtb', CORE, crate='core')
        step('bodies', 'app.rtb', '--interface', 'core.rti', '--codegen-interface', 'core.rtc', source)
        step('object', 'core.rto', '-O3', 'core.rtb', crate='core')
        step('object', 'app.rto', '-O3', 'app.rtb', 'core.rtb')
        step('link', obj, '--unproved', 'core.rto', 'app.rto')
    else:
        flags = ['--baseline'] if mode == 'baseline' else ['-O3', '--whole-program']
        step('build', obj, '--unproved', *flags, f'core={CORE}', f'app={source},core')
    LIB['calls'].program(obj, 42)
    return obj


def shift(k):
    # LSL X3, X3, #k aliases UBFM X3, X3, #(-k mod 64), #(63-k).
    return 0xd3400063 | (((-k) % 64) << 16) | ((63-k) << 10)


def check(obj, control=None):
    data = bytearray(obj.read_bytes())
    text = LIB['calls'].section(data)
    symbols = subprocess.check_output(['nm', '-n', obj], text=True)
    rows = {}
    for j, n in enumerate(SIZES):
        for index, kind in enumerate(('array', 'slice', 'store')):
            name = f'{kind}{n}'
            start, words = LIB['entry'](text, symbols, name)
            if words[5] >> 26 != 5:
                raise ValueError((name, 'missing overflow branch'))
            words[5] = 0x14000000
            rows[name] = words
            if control is None:
                seq = [0xd2800011 | (n << 5), 0x9b117c63]
                i, = [i for i in range(len(words)) if words[i:i+2] == seq]
                if words[i+2] not in (0xab030000, 0xab030021):
                    raise ValueError((name, 'expected ADDS'))
                continue
            expected = control[name].copy()
            if n in POWERS:
                i = expected.index(0x9b117c63)-1
                expected[i:i+2] = [shift(n.bit_length()-1)]
            if words != expected:
                raise ValueError((name, expected, words))
            # Reduce a shift by one without leaving the allocated array.
            if obj.stem == 'object' and n == (2, 8, 128)[index]:
                offset = start+4*i
                struct.pack_into('<I', text, offset, shift(n.bit_length()-2))
                mutant = obj.with_name('wrong-'+name+'.o')
                mutant.write_bytes(data)
                struct.pack_into('<I', text, offset, words[i])
                LIB['calls'].program(mutant, 3*j+index+1)
    return rows


def run(work, old, new):
    src = work/'main.rt'
    fixture(src)
    for version in ('before', 'after'):
        (work/version).mkdir()
    for mode in ('baseline', 'whole', 'object'):
        before = build(old, work/'before', src, mode)
        after = build(new, work/'after', src, mode)
        if mode == 'baseline':
            if before.read_bytes() != after.read_bytes():
                raise ValueError('baseline object changed')
        else:
            check(after, check(before))
    print('Six programs passed with byte-identical baseline objects.')
    print('21 shifts and nine controls in each O3 mode. Three wrong shifts detected.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('control', type=Path)
    parser.add_argument('current', type=Path)
    parser.add_argument('--work', type=Path)
    args = parser.parse_args()
    if args.work:
        args.work.mkdir()
        run(args.work.resolve(), args.control.resolve(), args.current.resolve())
    else:
        with tempfile.TemporaryDirectory() as tmp:
            run(Path(tmp), args.control.resolve(), args.current.resolve())
