# SPDX-License-Identifier: Apache-2.0
"""Check exact Apple instruction words and power-of-two stride semantics."""
import argparse
import ctypes
import json
import os
import runpy
from collections import Counter
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'M7-writes'))
from measure import section
sys.path.insert(0, str(HERE.parent / 'M7-stride'))
scratch = runpy.run_path(str(HERE.parent / "M7-stride/check.py"))["scratch"]
from liveness import relative
sys.path.insert(0, str(HERE.parent / 'M7-bool'))
from scratch import REGISTER, PLAIN, overwrite, edges, LINE

CASES = [(power, b, d) for power in range(1, 8) for b in (0, 1) for d in (0, 1)]


def native(root):
    asm = ['.text', '.p2align 2']
    for power, b, d in CASES:
        for k in (0, 1):
            name = f'_stride_{power}{b}{d}{k}'
            asm.extend([f'.globl {name}', name + ':', 'mov x17, #99'])
            if not k:
                asm.extend([f'mov x17, #{1 << power}', 'mul x3, x3, x17'])
            else:
                asm.append(f'lsl x3, x3, #{power}')
            asm.extend([f'adds x{d}, x{b}, x3', 'mrs x4, nzcv',
                        'stp x0, x1, [x2]', 'stp x3, x4, [x2, #16]', 'str x17, [x2, #32]', 'ret'])
    (root/'stride.s').write_text('\n'.join(asm) + '\n')
    subprocess.run(['clang', '-arch', 'arm64', '-c', 'stride.s', '-o', 'stride.o'], cwd=root, check=True)
    subprocess.run(['clang', '-arch', 'arm64', '-dynamiclib', 'stride.o', '-o', 'stride.dylib'],
                   cwd=root, check=True)
    code = section((root/'stride.o').read_bytes())
    if len(code) != 68 * len(CASES):
        raise ValueError('unexpected assembly layout')
    lib = ctypes.CDLL(str(root/'stride.dylib'))
    u = ctypes.c_uint64
    words = []
    sign = 1 << 63
    mask = (1 << 64) - 1
    inputs = [0, 1, 2, 1 << 32, sign - 1, sign, sign + 1, mask - 1, mask]
    for i, (power, b, d) in enumerate(CASES):
        words.append(struct.unpack_from('<3I', code, 68*i+4) + struct.unpack_from('<2I', code, 68*i+40))
        for k in (0, 1):
            fn = getattr(lib, f'stride_{power}{b}{d}{k}')
            fn.argtypes = [u, u, ctypes.POINTER(u), u]
            fn.restype = None
            for x in inputs:
                for y in inputs:
                    regs = [x, x ^ mask]
                    offset = (y << power) & mask
                    z = regs[b] + offset
                    r = z & mask
                    v = int(bool((regs[b] ^ r) & (offset ^ r) & sign))
                    flags = (8 * (r >> 63) + 4 * (r == 0) + 2 * (z >> 64) + v) << 28
                    out = (u * 5)()
                    fn(*regs, out, y)
                    regs[d] = r
                    if list(out) != regs + [offset, flags, 99 if k else 1 << power]:
                        raise ValueError((power, b, d, k, x, y, list(out)))
    print(2 * len(CASES) * len(inputs)**2, 'native executions with NZCV and X17 readback')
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
        for i, ((power, b, d), row) in enumerate(zip(CASES, words)):
            name = f'stride-{power}{b}{d}'
            names.append(name)
            changed = list(row)
            if negative:
                changed[i % 5] ^= (32, 65536, 32, 1024, 1 << 29)[i % 5]
            values = ' '.join(map(hex, changed))
            source += f'\npub {name} : Same {values} {power} {b} {d}\n{name} = certify {power} {b} {d} omega omega omega omega omega\n'
        (root/'src/Lib.antt').write_text(source)
        p = subprocess.run([os.environ['ANTT'], 'check', '-j', '1', '--no-cache', '--no-advice',
                            'src/Lib.antt'], cwd=root, capture_output=True, text=True, timeout=120)
        log = p.stdout + p.stderr
        if negative:
            if p.returncode != 1 or any(f'in `{name}`' not in log for name in names):
                raise ValueError(log[:2000])
            print('Rejected', len(names), 'instruction mutations')
        elif p.returncode or '0 with holes' not in log:
            raise ValueError(log[:2000])
        else:
            print(log.strip())


def walk(code, sites, decoded):
    inner = {i+j for i in sites for j in (1, 2)}
    for i, w in enumerate(code):
        delta = relative(w)
        if delta is not None and i+delta in inner:
            raise ValueError('branch into sequence')
    seen = set()
    stack = [i+3 for i in sites]
    stats = Counter()
    while stack:
        pc = stack.pop()
        if pc in seen:
            continue
        seen.add(pc)
        if pc not in decoded or pc in inner:
            raise ValueError(f'invalid successor at {4*pc:#x}')
        w = code[pc]
        op, args = decoded[pc]
        if pc in sites:
            # Replacing an adjacent candidate also removes its X17 write.
            stack.append(pc+3)
        elif w in (0xd65f03c0, 0xd4200000):
            stats[op] += 1
        elif overwrite(w):
            stats['kill'] += 1
        elif edges(pc, w):
            stack.extend(edges(pc, w))
        elif w >> 26 == 37:
            # IP1 is not an argument. Follow the continuation even if the
            # callee could overwrite IP1, to check both possibilities.
            stats['ABI calls'] += 1
            stack.append(pc+1)
        elif (op in PLAIN or op in ('cset', 'stp')) and not REGISTER.search(args):
            stack.append(pc+1)
        else:
            raise ValueError(f'possible X17 dependency at {4*pc:#x}: {op} {args}')
    return dict(stats, reachable=len(seen))


def audit(path, text, rows):
    code = [w for w, in struct.iter_unpack('<I', text)]
    shifts = {row[:3]: k for row, (k, _, _) in zip(rows, CASES)}
    sites = {i: shifts[tuple(code[i:i+3])] for i, w in enumerate(code)
             if w & 0xff80001f == 0xd2800011 and tuple(code[i:i+3]) in shifts}
    if not sites:
        raise ValueError('missing power-of-two triples')
    print('Candidate shifts', dict(Counter(sites.values())))
    # Match each visited instruction to the raw word in the linked section.
    output = subprocess.check_output(['xcrun', 'llvm-objdump', '-d', '--section=__text', path], text=True)
    decoded = {}
    base = None
    for line in output.splitlines():
        match = LINE.match(line)
        if not match:
            continue
        addr, word, op, args = match.groups()
        if base is None:
            base = int(addr, 16)
        pc = (int(addr, 16)-base)//4
        if not 0 <= pc < len(code) or pc in decoded or code[pc] != int(word, 16):
            raise ValueError(f'disassembly mismatch at {addr}')
        decoded[pc] = (op, args.split(';', 1)[0])
    if not sites.keys() <= decoded.keys():
        raise ValueError('missing stride disassembly')
    stats = walk(code, sites, decoded)
    print('X17 flow subject to call and return ABI', stats)
    # Force a read on the taken path, or just after a call.
    pc = min(sites)+3
    for branch, delta in [(0x54000040, 2), (0x94000002, 1)]:
        mutated = list(code)
        mutated[pc:pc+3] = [branch, 0xd2800011, 0xd2800011]
        mutated[pc+delta] = 0xaa1103e6
        try:
            walk(mutated, sites, {**decoded, pc+delta: ('mov', 'x6, x17')})
        except ValueError as error:
            if 'possible X17 dependency' not in str(error):
                raise
        else:
            raise ValueError('missed X17 dependency')
    print('Rejected branch and call continuation dependencies')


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
        shift = runpy.run_path(str(HERE.parent/'M6-stride-power/check.py'))['shift']
        for (power, _, _), row in zip(CASES, words):
            if row[3] != shift(power):
                raise ValueError('M6 candidate differs from Apple LSL')
        prove(root, words)
        if args.before:
            image = args.before.read_bytes()
            if struct.unpack_from('<I', image, 12)[0] != 2:
                raise ValueError('--before requires a linked Mach-O executable')
            audit(args.before, section(image), words)
