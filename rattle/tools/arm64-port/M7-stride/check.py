# SPDX-License-Identifier: Apache-2.0
"""Check exact Apple instruction words and unit-stride semantics."""
import argparse
import ctypes
import json
import os
import re
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'M7-writes'))
from measure import section

PAIRS = [(0, 0), (0, 1), (1, 0), (1, 1)]


def scratch(source):
    body = source.split('pub fn number(r: Register) -> u32 {', 1)[1].split('\n}', 1)[0]
    rows = re.findall(r'Register::(R\w+) => (SP|\d+),', body)
    assigned = dict(rows)
    if ('pub const OPERAND: u32 = 17;' not in source or len(rows) != 16 or len(assigned) != 16
            or '17' in assigned.values() or [assigned.get(k) for k in ('Rcx', 'Rsi', 'Rdi')]
            != ['3', '1', '0']):
        raise ValueError('unexpected ARM64 register assignment')


def native(root):
    asm = ['.text', '.p2align 2']
    for b, d in PAIRS:
        for k in (0, 1):
            name = f'_stride_{b}{d}{k}'
            asm.extend([f'.globl {name}', name + ':', 'mov x17, #99'])
            if not k:
                asm.extend(['mov x17, #1', 'mul x3, x3, x17'])
            asm.extend([f'adds x{d}, x{b}, x3', 'mrs x4, nzcv',
                        'stp x0, x1, [x2]', 'stp x3, x4, [x2, #16]', 'str x17, [x2, #32]', 'ret'])
    (root/'stride.s').write_text('\n'.join(asm) + '\n')
    subprocess.run(['clang', '-arch', 'arm64', '-c', 'stride.s', '-o', 'stride.o'], cwd=root, check=True)
    subprocess.run(['clang', '-arch', 'arm64', '-dynamiclib', 'stride.o', '-o', 'stride.dylib'],
                   cwd=root, check=True)
    code = section((root/'stride.o').read_bytes())
    if len(code) != 64 * len(PAIRS):
        raise ValueError('unexpected assembly layout')
    lib = ctypes.CDLL(str(root/'stride.dylib'))
    u = ctypes.c_uint64
    words = []
    sign = 1 << 63
    mask = (1 << 64) - 1
    inputs = [0, 1, 2, 1 << 32, sign - 1, sign, sign + 1, mask - 1, mask]
    for i, (b, d) in enumerate(PAIRS):
        words.append(struct.unpack_from('<3I', code, 64*i+4) + struct.unpack_from('<I', code, 64*i+40))
        for k in (0, 1):
            fn = getattr(lib, f'stride_{b}{d}{k}')
            fn.argtypes = [u, u, ctypes.POINTER(u), u]
            fn.restype = None
            for x in inputs:
                for y in inputs:
                    regs = [x, x ^ mask]
                    z = regs[b] + y
                    r = z & mask
                    v = int(bool((regs[b] ^ r) & (y ^ r) & sign))
                    flags = (8 * (r >> 63) + 4 * (r == 0) + 2 * (z >> 64) + v) << 28
                    out = (u * 5)()
                    fn(*regs, out, y)
                    regs[d] = r
                    if list(out) != regs + [y, flags, 99 if k else 1]:
                        raise ValueError((b, d, k, x, y, list(out)))
    print(2 * len(PAIRS) * len(inputs)**2, 'native executions with NZCV and X17 readback')
    return words


def prove(root, words):
    project = json.loads((HERE/'antt-project.json').read_text())
    project['mounts'] = {k: str((HERE/v).resolve()) for k, v in project['mounts'].items()}
    (root/'antt-project.json').write_text(json.dumps(project))
    (root/'src').mkdir()
    model = (HERE/'src/Lib.antt').read_text()
    for negative in (False, True):
        source = model
        names = []
        for i, ((b, d), row) in enumerate(zip(PAIRS, words)):
            name = f'stride-{b}{d}'
            names.append(name)
            changed = list(row)
            if negative:
                changed[i] ^= (96, 65536, 32, 1 << 29)[i]
            values = ' '.join(map(hex, changed))
            source += f'\npub {name} : Same {values} {b} {d}\n{name} = certify {b} {d} omega omega\n'
        if negative:
            source += '''
pub scratch-live : (s : State) → (movz s 0xd2800031).reg 17 ≡ s.reg 17
scratch-live s = refl
'''
            names.append('scratch-live')
        (root/'src/Lib.antt').write_text(source)
        p = subprocess.run([os.environ['ANTT'], 'check', '-j', '1', '--no-cache', '--no-advice',
                            'src/Lib.antt'], cwd=root, capture_output=True, text=True, timeout=120)
        log = p.stdout + p.stderr
        if negative:
            if p.returncode != 1 or any(f'in `{name}`' not in log for name in names):
                raise ValueError(log[:2000])
            print('Rejected four instruction mutations and live scratch assertion')
        elif p.returncode or '0 with holes' not in log:
            raise ValueError(log[:2000])
        else:
            print(log.strip())


def census(path, words):
    code = bytes(section(path.read_bytes()))
    prefix = struct.pack('<2I', *words[0][:2])
    known = {row[2]: 0 for row in words}
    pos = code.find(prefix)
    while pos >= 0:
        if pos % 4 == 0:
            add, = struct.unpack_from('<I', code, pos + 8)
            if add not in known:
                raise ValueError(('uncovered continuation', pos, hex(add)))
            known[add] += 1
        pos = code.find(prefix, pos+1)
    if not sum(known.values()):
        raise ValueError('expected a pre-optimization fixture with unit strides')
    print('Exact aligned triples by (base, destination)', dict(zip(PAIRS, known.values())))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--before', type=Path)
    args = parser.parse_args()
    source = (HERE.parents[2]/'compiler/backend/arm64/assembler/src/encode.rt').read_text()
    scratch(source)
    try:
        scratch(source.replace('Register::Rax => 6,', 'Register::Rax => 17,'))
    except ValueError:
        pass
    else:
        raise ValueError('failed to reject scratch alias')
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        words = native(root)
        prove(root, words)
        if args.before:
            census(args.before, words)
