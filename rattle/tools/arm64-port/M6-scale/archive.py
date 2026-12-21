# SPDX-License-Identifier: Apache-2.0
"""Compare source-level power-of-two products across native archives."""
import argparse
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent/'M6-logic'))
from masks import build, calls, entry


def fixture(work):
    leaves, checks, cases = [], [], {}
    for width in (32, 64):
        for factor in (2, 15, 16, 17, 64):
            for left in (False, True):
                name = f'scale_{width}_{factor}_{int(left)}'
                expr = f'{factor} * x' if left else f'x * {factor}'
                leaves.append(f'#[inline(never)]\nfn {name}(x: u{width}) -> u{width} {{ {expr} }}')
                cases[name] = factor
                # Strict products must fit. The upper boundary stresses the sign bit.
                for x in (0, 1, 123, (2**width-1)//factor):
                    checks.append(f'if {name}({x}) != {x*factor} {{ return {len(cases)}; }}')
    # Keep the real encoder helper visible to selection.
    encoder = Path(__file__).resolve().parents[3]/'compiler/backend/arm64/encode/src/imm.rt'
    half, = re.findall(r'^pub fn half\(.*?^}', encoder.read_text(), re.M | re.S)
    leaves.extend(['#[inline(never)]', half])
    cases['half'] = 16
    for hw in range(4):
        value = 0x9abcddef12345678
        answer = (value >> (16*hw)) & 65535
        checks.append(f'if half({value}, {hw}) != {answer} {{ return 21; }}')
    source = work/'scale.rt'
    source.write_text('\n'.join(leaves + ['fn main() -> u8 {'] + checks + ['42', '}']))
    return source, cases


def compare(old, new, factor):
    if factor in (15, 17):
        return old == new
    if len(old) != len(new) + 1:
        return False
    mov = 0xd2800010 | (factor << 5)
    if old.count(mov) != 1:
        return False
    i = old.index(mov)
    mul = old[i+1]
    width = 64 if mul >> 31 else 32
    n, m = (mul >> 5) & 31, (mul >> 16) & 31
    if mul & 0x7fe0fc00 != 0x1b007c00 or (n == 16) == (m == 16):
        return False
    src = n if m == 16 else m
    k = factor.bit_length()-1
    word = (0xd3400000 if width == 64 else 0x53000000) | ((width-k) << 16)
    word |= ((width-k-1) << 10) | (src << 5) | (mul & 31)
    return old[:i] == new[:i] and new[i] == word and old[i+2:] == new[i+1:]


def run(work, old, new):
    source, cases = fixture(work)
    build(work, new, 'baseline', source, cases)
    before = build(work, old, 'control', source, cases)
    after = build(work, new, 'native', source, cases)
    for name, factor in cases.items():
        if not compare(before[name], after[name], factor):
            raise ValueError((name, list(map(hex, before[name])), list(map(hex, after[name]))))
    # Change only half's LSL #4 into LSL #3 and require the helper check to fail.
    obj = work/'native.o'
    data = bytearray(obj.read_bytes())
    text = calls.section(data)
    symbols = subprocess.check_output(['nm', '-n', obj], text=True)
    start, words = entry(text, symbols, 'half')
    site, = [i for i, word in enumerate(words) if word & 0xfffffc00 == 0xd37cec00]
    struct.pack_into('<I', text, start+4*site, 0xd37df000 | (words[site] & 1023))
    broken = work/'wrong-shift.o'
    broken.write_bytes(data)
    calls.program(broken, 21)
    print('13 shorter leaves including half, 8 unchanged products, 84 checks per executable')
    print('Detected wrong shift in encoder helper')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('old', type=Path)
    parser.add_argument('new', type=Path)
    parser.add_argument('--work', type=Path)
    args = parser.parse_args()
    if args.work:
        args.work.mkdir(parents=True)
        run(args.work, args.old, args.new)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            run(Path(tmp), args.old, args.new)
