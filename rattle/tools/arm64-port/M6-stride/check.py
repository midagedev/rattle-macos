# SPDX-License-Identifier: Apache-2.0
"""Compare short helpers across baseline, whole-program and per-crate O3."""
import argparse
from pathlib import Path
import runpy
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
LIB = runpy.run_path(str(HERE.parent/'M6-bool/check.py'))
CASES = {'array': 1, 'slice': 1, 'wide': 4, 'pairs': 2, 'set': 1}


def build(work, compiler, mode):
    def step(action, target, *args, crate='app'):
        subprocess.run([compiler, action, '--threads', '1', '--target', 'aarch64-macos',
                        '--crate-name', crate, '--library-crates', 'core', '--output', target,
                        *args], cwd=work, check=True, timeout=60)

    obj = work/(mode+'.o')
    if mode == 'object':
        step('interface', 'core.rti', '--codegen-output', 'core.rtc', HERE/'core.rt', crate='core')
        step('bodies', 'core.rtb', HERE/'core.rt', crate='core')
        step('bodies', 'app.rtb', '--interface', 'core.rti',
             '--codegen-interface', 'core.rtc', HERE/'main.rt')
        step('object', 'core.rto', '-O3', 'core.rtb', crate='core')
        step('object', 'app.rto', '-O3', 'app.rtb', 'core.rtb')
        step('link', obj, '--unproved', 'core.rto', 'app.rto')
    else:
        opt = ['--baseline'] if mode == 'baseline' else ['-O3', '--whole-program']
        step('build', obj, '--unproved', *opt, f'core={HERE}/core.rt', f'app={HERE}/main.rt,core')
    LIB['calls'].program(obj, 42)
    return obj


def inspect(obj, optimized, mutate):
    symbols = subprocess.check_output(['nm', '-n', obj], text=True)
    data = bytearray(obj.read_bytes())
    text = LIB['calls'].section(data)
    results = {}
    for name, size in CASES.items():
        start, words = LIB['entry'](text, symbols, name)
        if words[5] >> 26 != 5:
            raise ValueError((name, 'expected overflow branch'))
        words[5] = 0x14000000  # Distance to the overflow handler depends on layout.
        add = 0xab030000 if 0xab030000 in words else 0xab030021
        i, = [i for i, w in enumerate(words) if w == add]
        if size == 1 and optimized:
            if 0x9b117c63 in words or words[i-1] & 31 != 3:
                raise ValueError((name, 'unexpected byte stride', words))
            if mutate:
                # Use XZR in place of the index. All test positions are nonzero.
                offset = start + 4*i
                struct.pack_into('<I', text, offset, add | (31 << 16))
                mutant = obj.with_name(f'wrong-{name}.o')
                mutant.write_bytes(data)
                struct.pack_into('<I', text, offset, add)
                LIB['calls'].program(mutant, list(CASES).index(name)+1)
        else:
            if words[i-2:i] != [0xd2800011 | (size << 5), 0x9b117c63]:
                raise ValueError((name, 'missing control multiply', words))
        results[name] = words
    return results


def run(work, control, current):
    before = {}
    for version, compiler in [('before', control), ('after', current)]:
        path = work/version
        path.mkdir()
        for mode in ('baseline', 'whole', 'object'):
            optimized = version == 'after' and mode != 'baseline'
            obj = build(path, compiler, mode)
            results = inspect(obj, optimized, optimized and mode == 'object')
            if version == 'before':
                before[mode] = results
                continue
            for name, size in CASES.items():
                expected = before[mode][name].copy()
                if optimized and size == 1:
                    pos = expected.index(0x9b117c63)
                    del expected[pos-1:pos+1]
                if expected != results[name]:
                    raise ValueError((mode, name, expected, results[name]))
    if (work/'before/baseline.o').read_bytes() != (work/'after/baseline.o').read_bytes():
        raise ValueError('baseline object changed')
    print('Baseline objects are byte-identical')
    print('Six programs passed, three bad indices detected. Only byte scaling removed in both O3 modes.')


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
