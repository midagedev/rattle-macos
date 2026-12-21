# SPDX-License-Identifier: Apache-2.0
"""Run separately compiled integer helpers against an independent caller oracle."""
import argparse
import os
from pathlib import Path
import re
import runpy
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
BOOL = runpy.run_path(str(HERE.parent/'M6-bool/check.py'))
calls = BOOL['calls']


def literal(x, ty):
    width = int(ty[1:])
    x %= 1 << width
    if ty.startswith('i') and x >= 1 << (width-1):
        x -= 1 << width
        if x == -(1 << (width-1)):
            return f'({x+1} - 1)'
    return str(x)


def fixture(work):
    # A minimal library crate can declare the same MIR intrinsic as core.
    src = BOOL['fixture'](work).read_text()
    leaves, main = src.split('fn main() -> u8 {')
    checks = re.sub(r'if (\w+)\(', r'if std::\1(', main.rsplit('42', 1)[0]).splitlines()
    leaves += (HERE.parent/'M6-lookup/source.rt').read_text().replace('pub fn ', '#[inline(never)]\nfn ')
    for i, name in enumerate(re.findall(r'^fn (keep_\w+|return\d+|changed|other)\(', leaves, re.M)):
        top = (1 << (32 if name.endswith('32') else 64))-1
        for x in (0, 1, top//3, top):
            for y in (0, 1, top//5, top):
                want = x & y if name == 'other' else x & (x ^ y) if name == 'changed' else x
                checks.append(f'if std::{name}({x}, {y}) != {want} {{ return {50+i}; }}')
    for i, ty in enumerate(('u32', 'i32', 'u64', 'i64')):
        high = 1 << (int(ty[1:])-1)
        for j, factor in enumerate((16, -7 if ty.startswith('i') else 17)):
            name = f'product_{ty}_{j}'
            leaves += f'\n#[inline(never)]\nfn {name}(x: {ty}) -> {ty} {{ wrapping_mul(x, {factor}) }}\n'
            for x in [0, 1, -1, 2, -2, high-1, high, high+1, 0x89abcdef01234567]:
                checks.append(f'if std::{name}({literal(x, ty)}) != {literal(x*factor, ty)} '
                              f'{{ return {60+2*i+j}; }}')
    helpers = re.findall(r'^fn (\w+)\(', leaves, re.M)
    (work/'lib.rt').write_text('#[intrinsic = "wrapping_mul"]\n'
                               'fn wrapping_mul<T>(left: T, right: T) -> T;\n'
                               + leaves.replace('fn ', 'pub fn '))
    (work/'app.rt').write_text('\n'.join(['fn main() -> u8 {', *checks, '42', '}']))
    return helpers, sum('if ' in line for line in checks)


def execute(obj, expected):
    exe = obj.with_suffix('')
    subprocess.run(['cc', '-arch', 'arm64', obj, obj.parent/'shim.o', obj.parent/'threads.o',
                    '-o', exe], check=True)
    proc = subprocess.run([exe], capture_output=True, timeout=30)
    if (proc.returncode, proc.stdout, proc.stderr) != (expected, b'', b''):
        raise ValueError((obj.name, expected, proc.returncode, proc.stdout, proc.stderr))


def inspect(obj, names, direct):
    data = bytearray(obj.read_bytes())
    text = calls.section(data)
    symbols = subprocess.check_output(['nm', '-n', obj], text=True)
    # The helper functions are in the tiny library crate, not the caller.
    symbols = symbols.replace('std::', 'app::')
    entries = {name: BOOL['entry'](text, symbols, name) for name in names}
    for name, _, cc in BOOL['conditions']:
        _, words = entries['cmp_'+name]
        pattern = [BOOL['cset'](cc, 6)] if direct else BOOL['old'](cc)
        if sum(words[i:i+len(pattern)] == pattern for i in range(len(words))) != 1:
            raise ValueError((obj.name, name, list(map(hex, words))))
    if obj.stem == 'baseline':
        return
    for name, (_, words) in entries.items():
        if name.startswith('keep_'):
            move = 0x2a0003e0 if name.endswith('32') else 0xaa0003e0
            if words[7:] != [move, 0x14000001, 0xaa0003e6, 0x910003bf, 0xa8c17bfd, 0xd65f03c0]:
                raise ValueError(('absorption', name, words))
        if name.startswith('product_'):
            _, ty, variant = name.split('_')
            instruction = {'0': (0x531c6c01, 0xd37cec01), '1': (0x1b107c01, 0x9b107c01)}
            if words.count(instruction[variant][ty.endswith('64')]) != 1:
                raise ValueError(('scale or retained product', name, words))
            if words[-4] != (0x93407c06 if ty == 'i32' else 0xaa0003e6):
                raise ValueError(('return extension', name, words))
    if obj.stem != 'native':
        return

    def mutate(name, before, after, failure):
        start, words = entries[name]
        index, = [i for i, w in enumerate(words) if w == before]
        offset = start+4*index
        struct.pack_into('<I', text, offset, after)
        mutant = obj.with_name(f'wrong-{name}-{failure}.o')
        mutant.write_bytes(data)
        struct.pack_into('<I', text, offset, before)
        execute(mutant, failure)

    for name, _, cc in BOOL['conditions']:
        dest = 6 if direct else 17
        mutate('cmp_'+name, BOOL['cset'](cc, dest), BOOL['cset'](cc ^ 1, dest), cc+1)
    mutate('keep_and64', 0xaa0003e0, 0xaa0103e0, 50)
    mutate('product_i64_0', 0xd37cec01, 0xd37df001, 66)
    mutate('product_i32_1', 0x93407c06, 0x93403c06, 63)


def run(compiler, work, direct):
    names, count = fixture(work)
    if len(set(names)) != 31 or count != 265:
        raise ValueError(('check imported fixture coverage', names, count))
    for name in ('shim', 'threads'):
        subprocess.run(['cc', '-arch', 'arm64', '-c', calls.runtime/(name+'.c'),
                        '-o', work/(name+'.o')], check=True)

    def step(action, crate, output, *args):
        cmd = [compiler, action, '--target', 'aarch64-macos', '--crate-name', crate,
               '--threads', '1', '--output', output, '--library-crates', 'std', *args]
        proc = subprocess.run(cmd, cwd=work, capture_output=True, text=True,
                              env={**os.environ, 'RATTLE_NATIVE_TRACE': '1'}, timeout=90)
        (work/(output+'.log')).write_text(proc.stderr)
        if proc.returncode:
            raise ValueError(proc.stderr[:1200])
        return proc.stderr

    interface = ['--interface', 'std.rti', '--codegen-interface', 'std.rtc']
    step('interface', 'std', 'std.rti', '--codegen-output', 'std.rtc', 'lib.rt')
    step('bodies', 'std', 'std.rtb', 'lib.rt')
    step('bodies', 'app', 'app.rtb', *interface, 'app.rt')
    step('object', 'std', 'base.rto', '--baseline', 'lib.rt')
    step('object', 'app', 'caller.rto', '--baseline', *interface, 'app.rt')
    log = step('object', 'std', 'opt.rto', '-O3', '--notes', 'std.rtb')
    step('object', 'app', 'client.rto', '-O3', 'app.rtb', 'std.rtb')
    # A retried attempt can emit decisions before its replacement is chosen.
    final = log.rsplit('native-object selection attempt begins (may be retried)', 1)[-1]
    decisions = re.findall(r'^native-arm64 (\S+) std::(\w+)$', final, re.M)
    reports = re.findall(r'experimental ARM64 O3 object: (.*)$', log, re.M)
    if direct and reports != ['21 selected, 10 locally rewritten, 0 baseline, 31 total function bodies']:
        raise ValueError(('unexpected final selection report', reports))
    expected = [('result-type' if name.startswith('cmp_') else 'selected', name) for name in names]
    if sorted(decisions) != sorted(expected):
        raise ValueError(('unexpected selection', decisions))
    for mode, lib, app in [('baseline', 'base', 'caller'), ('mixed', 'opt', 'caller'),
                           ('native', 'opt', 'client')]:
        step('link', 'app', mode+'.o', '--unproved', lib+'.rto', app+'.rto')
        execute(work/(mode+'.o'), 42)
        inspect(work/(mode+'.o'), names, direct and mode != 'baseline')
    print('13 wrong-code mutations detected')
    print(f'{len(names)} helpers, {count} calls per executable')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('compiler', type=Path)
    parser.add_argument('--work', type=Path)
    parser.add_argument('--direct-bool', action='store_true', help='require CSET W6 in O3 helpers')
    args = parser.parse_args()
    if args.work:
        args.work = args.work.resolve()
        args.work.mkdir()
        run(args.compiler.resolve(), args.work, args.direct_bool)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            run(args.compiler.resolve(), Path(tmp), args.direct_bool)
