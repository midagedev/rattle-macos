# SPDX-License-Identifier: Apache-2.0
"""Prove indexed store forwarding and bind certificates to linked assembler sites."""
import argparse
import bisect
from collections import Counter
import json
from pathlib import Path
import re
import runpy
import sys
import tempfile

HERE = Path(__file__).resolve().parent
FORWARD = HERE.parent/'M7-forward'
sys.path.insert(0, str(FORWARD))
from frame import walk
from sites import branches, text


def entries(root, control):
    _, old, rel, names = text(control, 1)
    _, new, new_rel, new_names = text(root/'native.o', 1)
    base, live, live_rel, symbols = text(root/'native', 2)
    if names != new_names or rel != new_rel or len(old) != len(new) or len(live) < len(new):
        raise ValueError('incompatible control layout')
    expected = Counter((name, int(n)) for n, name in re.findall(
        r'^native-local indexed (\d+) (.+)$', (root/'native.log').read_text(), re.M))
    starts = sorted(names) + [len(old)]
    edges = list(branches(live))
    blocked = rel | live_rel | set(names) | set(symbols)
    blocked.update(j for _, j in edges)
    blocked.update(j for _, j in branches(old))
    overflow, = [i for i, labels in symbols.items() if '_overflow' in labels]
    counts = Counter()
    proofs = {}
    for a, end in zip(starts, starts[1:]):
        active = None
        for i in range(a, end-3):
            mov = old[i]
            if (mov & 0xffe0001f != 0x92800011 or old[i+1] != 0xf8316ba6
                    or old[i+2] != mov or old[i+3] & ~31 != 0xf8716ba0
                    or old[i:i+4] == new[i:i+4]):
                continue
            if active is None:
                p = new[a:a+7]
                if (p[:2] != (0xa9bf7bfd, 0x910003fd) or p[2] & 0xffc003ff != 0xd10003a6
                        or p[3:5] != (0xeb1b00df, 0x5400004a) or p[5] >> 26 != 5
                        or p[6] != 0x910000df or old[a:a+7] != p or live[a+5] >> 26 != 5
                        or live[a:a+5] != p[:5] or live[a+6] != p[6]
                        or not names[a].intersection(symbols.get(a, ()))
                        or any(new[j] != live[j] and j not in rel for j in range(a, end))
                        or any(w & 0xfe000000 == 0xd6000000 and w != 0xd65f03c0
                               for w in live[a:end])):
                    raise ValueError(f'unexpected linked frame at {4*a:#x}')
                frame = p[2] >> 10 & 4095
                active = walk(live, a, end, overflow)
            if (any(j in blocked or j not in active for j in range(i, i+4))
                    or old[i+3] & 31 not in (0, 1, 6) or live[i:i+4] != new[i:i+4]):
                raise ValueError(f'unsafe site at {4*i:#x}')
            counts[a] += 1
            proofs.setdefault((frame, *old[i:i+4], *live[i:i+4]), base+4*i)
    for src, dest in edges:
        if 0 <= dest < len(old):
            k = bisect.bisect_right(starts, dest)-1
            a, end = starts[k:k+2]
            if a in counts and a != dest and not a <= src < end:
                raise ValueError('external branch into frame')
    for a, n in counts.items():
        key, = [k for k in expected if expected[k] and k[0] in names[a] and k[1] == n]
        expected[key] -= 1
    if not proofs or +expected:
        raise ValueError(f'missing indexed rewrites {+expected}')
    print(f'{sum(counts.values())} linked sites in {len(counts)} functions, {len(proofs)} distinct tuples')
    return proofs


def witness(name, words):
    args = ' '.join(map(str, words))
    return (f'\npub {name} : Site {args}\n'
            f'{name} = certify {args} omega refl refl refl omega refl omega '
            'refl refl refl omega refl refl refl refl\n')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--assembler', type=Path)
    parser.add_argument('--control', type=Path, help='control object (default old.o)')
    args = parser.parse_args()
    if args.control and not args.assembler:
        parser.error('--control requires --assembler')
    mov = 0x92800011 | (263 << 5)
    valid = [272, mov, 0xf8316ba6, mov, 0xf8716ba0, mov, 0xf8316ba6, 0xd503201f, 0xaa0603e0]
    bad = {}
    for j, (i, w) in enumerate([(0, 256), (0, 264), (0, 4096), (1, mov ^ 1),
                                (1, mov ^ 0x200000), (2, 0xf8316ba1), (3, mov ^ 256),
                                (4, 0xb8716ba0), (4, 0xf8716ba1), (5, mov ^ 32),
                                (6, 0xf8316ba0), (7, mov), (8, 0xd503201f), (8, 0xaa0703e0)]):
        words = valid.copy()
        words[i] = w
        label = f'bad-{j}'
        bad[label] = witness(label, words)
    for offset in (256, 263, 280):
        words = valid.copy()
        words[1] = words[3] = words[5] = 0x92800011 | ((offset-1) << 5)
        label = f'bad-slot-{offset}'
        bad[label] = witness(label, words)
    source = (HERE/'src/Lib.antt').read_text()
    positive = witness('sample', valid)
    if args.assembler:
        proofs = entries(args.assembler, args.control or args.assembler/'old.o')
        positive += ''.join(witness(f'site-{pc:x}', words) for words, pc in proofs.items())
    project = json.loads((HERE/'antt-project.json').read_text())
    project['mounts'] = {k: str((HERE/v).resolve()) for k, v in project['mounts'].items()}
    check = runpy.run_path(str(FORWARD/'check.py'))['check']
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'src').mkdir()
        (root/'antt-project.json').write_text(json.dumps(project))
        check(root, source + positive)
        check(root, source + ''.join(bad.values()), bad)


if __name__ == '__main__':
    main()
