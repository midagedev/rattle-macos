# SPDX-License-Identifier: Apache-2.0
"""Time retained native M6-scale leaves on Apple Silicon."""
import argparse
from pathlib import Path
import re
from statistics import median
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'M6-scale'))
from archive import calls, compare, entry, fixture


def load(obj, tag, names, asm):
    text = calls.section(obj.read_bytes())
    symbols = subprocess.check_output(['nm', '-n', obj], text=True)
    addr, = re.findall(r'^([0-9a-f]+) [Tt] _overflow$', symbols, re.M)
    trap = int(addr, 16)
    if struct.unpack_from('<I', text, trap)[0] != 0xd4200000:
        raise ValueError('missing overflow trap')
    leaves = {}
    offsets = {}
    for name in names:
        start, words = entry(text, symbols, name)
        if words[5] >> 26 != 5 or start + 20 + (words[5] & 0x3ffffff)*4 != trap:
            raise ValueError('unexpected overflow branch')
        offsets[start] = name
        leaves[name] = words
        words[5] = 0x14000000  # Normalize comparison only. Use original bytes below.
    # Preserve the original relative layout, including the local BRK target.
    first = min(offsets)
    asm.append('.p2align 12')
    asm.append(f'.space {first % 4096}')
    for pc in range(first, trap + 4, 4):
        if pc in offsets:
            asm.append(f'L{tag}_{offsets[pc]}:')
        asm.append(f'.long {struct.unpack_from("<I", text, pc)[0]}')
    return leaves


def wrapper(tag, name, mode):
    # 8 direct calls per loop. The actual Rattle leaves return in X6.
    label = f'{tag}_{name}_{mode}'
    code = [f'.p2align 6\n.globl _{label}\n_{label}:',
            'stp x19,x20,[sp,#-48]!', 'stp x21,x22,[sp,#16]', 'stp x27,x30,[sp,#32]',
            'mov x27,#0', 'mov x19,x0', 'mov x20,x1', 'mov x21,#0',
            'mov x22,#0', 'mov x6,#0', '1:']
    for i in range(8):
        if name == 'half':
            code += [f'add x0,x20,#{i}', 'and w1,w6,#3' if mode == 'chain' else f'mov w1,#{i%4}']
        else:
            code += ['add x0,x20,x6' if mode == 'chain' else f'add x0,x20,#{i}', 'and x0,x0,#0xffffff']
        acc = 21 + i%2
        code += [f'bl L{tag}_{name}', f'add x{acc},x{acc},x6']
    code += ['add x20,x20,#13', 'subs x19,x19,#1', 'b.ne 1b', 'add x0,x21,x22',
             'ldp x27,x30,[sp,#32]', 'ldp x21,x22,[sp,#16]', 'ldp x19,x20,[sp],#48', 'ret']
    return label, code


def main(work, blocks, pairs):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        source, cases = fixture(tmp)
        if source.read_bytes() != (work/'scale.rt').read_bytes():
            raise ValueError('expected M6-scale fixture')
        asm = ['.text']
        old, new = [load(work/f'{tag}.o', tag, cases, asm) for tag in ('control', 'native')]
        declarations, table, groups = [], [], {}
        for name, factor in cases.items():
            if not compare(old[name], new[name], factor):
                raise ValueError('unexpected change in ' + name)
            groups[name] = 'half' if name == 'half' else 'unchanged' if factor in (15,17) else 'shift'
            for mode in ('chain', 'independent'):
                names = []
                for tag in ('control', 'native'):
                    label, code = wrapper(tag, name, mode)
                    declarations.append(f'extern uint64_t {label}(uint64_t, uint64_t);')
                    names.append(label)
                    asm.extend(code)
                table.append(f'{{"{name}", "{mode}", {factor if name != "half" else 0}, {", ".join(names)}}},')
        (tmp/'leaves.s').write_text('\n'.join(asm)+'\n')
        (tmp/'cases.h').write_text('\n'.join(declarations + ['static Case cases[] = {'] + table + ['};']))
        subprocess.run(['clang', '-arch', 'arm64', '-O3', '-Wall', '-Werror', '-I', tmp,
                        HERE/'bench.c', tmp/'leaves.s', '-o', tmp/'bench'], check=True)
        rows = subprocess.check_output([tmp/'bench', str(blocks), str(pairs)], text=True)
        samples = {}
        for line in rows.splitlines():
            name, mode, a, b = line.split()
            samples.setdefault((mode, groups[name]), {}).setdefault(name, []).append((int(a),int(b)))
        print(f'{pairs} alternating pairs x {8*blocks:,} calls per leaf, ns/call')
        print('mode           group        leaves    old     new     paired change   pair IQR')
        for (mode, group), leaves in sorted(samples.items()):
            # Median across leaves within each paired round, then across rounds.
            rounds = list(zip(*leaves.values()))
            a, b = [median(median(r[i] for r in sample) for sample in rounds)/(blocks*8) for i in (0,1)]
            pct = sorted(median((y/x-1)*100 for x,y in sample) for sample in rounds)
            print(f'{mode:<14} {group:<12} {len(leaves):>3}   {a:6.3f}  {b:6.3f}    '
                  f'{median(pct):+6.2f}%      [{pct[pairs//4]:+.2f}, {pct[3*pairs//4]:+.2f}]%')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('work', type=Path)
    p.add_argument('--blocks', type=int, default=131072)
    p.add_argument('--pairs', type=int, default=16)
    a = p.parse_args()
    if not 256 <= a.blocks <= 2**26 or not 4 <= a.pairs <= 1000 or a.pairs%2:
        p.error('use at least 256 blocks and an even pair count >=4')
    main(a.work, a.blocks, a.pairs)
