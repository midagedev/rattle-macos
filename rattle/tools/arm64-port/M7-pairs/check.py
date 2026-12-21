# SPDX-License-Identifier: Apache-2.0
"""Prove entry-spill equality and optionally certify real linked instruction windows."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent/'M6-pairs'), str(HERE.parent/'M7-forward')]
import artifact
import sites


def entries(root):
    artifact.verify(root)
    text, labels = artifact.read(root/'native.o')
    names = re.findall(r'^native-local pair (.+)$', (root/'native.log').read_text(), re.M)
    matches = artifact.find(text, labels, names)
    _, old, old_rel, old_names = sites.text(root/'old.o', 1)
    _, new, new_rel, new_names = sites.text(root/'native.o', 1)
    base, exe, live_rel, live_names = sites.text(root/'native', 2)
    if old_names != new_names or old_rel != new_rel:
        raise ValueError('changed symbols or text relocations')
    blocked = (old_rel | live_rel | set(new_names) | set(live_names)
               | {dst for code in (old, new, exe) for _, dst in sites.branches(code)})
    for offset, (entry, name) in matches.items():
        start = entry//4
        i = offset//4
        if (name not in live_names.get(start, ()) or any(j in blocked for j in range(i, i+4))
                or new[start:i+4] != exe[start:i+4]):
            raise ValueError(f'unexpected linked prologue, relocation or control edge in {name}')
        frame = new[start+2] >> 10 & 4095
        if i == start + 8:
            frame = (frame << 12) + ((new[start+3] >> 10) & 4095)
        yield (frame, base+offset, *old[i:i+4], *exe[i:i+4])


def witness(label, values):
    args = ' '.join(map(str, values))
    return (f'\npub {label} : Site {args}\n'
            f'{label} = certify {args} omega refl refl refl refl refl refl refl refl refl refl\n')


def mutations():
    valid = [32, 28, 0xaa0003e6, 0xf81e83a6, 0xaa0103e6, 0xf81e03a6,
             0xa93e03a1, 0xaa0103e6, 0xd503201f, 0xd503201f]
    bad = {}
    for j, (idx, wrong) in enumerate([(0, 16), (0, 40), (1, 29), (2, 0xaa0103e6),
                                      (3, 0xf81e03a6), (4, 0xaa0003e6), (5, 0xf81e83a6),
                                      (6, 0xa93e07a0), (6, 0xa93e83a1), (7, 0xaa0003e6),
                                      (8, 0xd65f03c0), (9, 0xd65f03c0)]):
        words = valid.copy()
        words[idx] = wrong
        label = f'bad-word-{j}'
        bad[label] = witness(label, words)
    for label, claim in [
        ('bad-order', 'load 8 (stp (λ i. 0) (λ i. i + 3) 0xa93e03a1) 0 ≡ 3'),
        ('bad-scratch', '(paired (λ i. 0) (λ i. i) 0 0 0).1 6 ≡ 0'),
        ('bad-flags', '(paired (λ i. 0) (λ i. i) 0 7 0).3 ≡ 0'),
        ('bad-pc', '(paired (λ i. 0) (λ i. i) 0 0 0).4 ≡ 8'),
    ]:
        bad[label] = f'\npub {label} : {claim}\n{label} = refl\n'
    return bad


def check(assembler):
    certs = [] if assembler is None else list(entries(assembler))
    project = json.loads((HERE/'antt-project.json').read_text())
    project['mounts'] = {k: str((HERE/v).resolve()) for k, v in project['mounts'].items()}
    source = (HERE/'src/Lib.antt').read_text()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'antt-project.json').write_text(json.dumps(project))
        path = root/'src/Lib.antt'
        path.parent.mkdir()
        cmd = [os.environ.get('ANTT', 'antt'), 'check', '-j', '1', '--no-cache', '--no-advice', path]
        path.write_text(source + ''.join(witness(f'pair-{pc:x}', (frame, pc, *words))
                                          for frame, pc, *words in certs))
        subprocess.run(cmd, check=True)
        bad = mutations()
        path.write_text(source + ''.join(bad.values()))
        run = subprocess.run(cmd, capture_output=True, text=True)
        log = run.stdout + run.stderr
        errors = set(re.findall(r'in `(bad-[a-z0-9-]+)`', log))
        if run.returncode != 1 or errors != set(bad) or f'{len(bad)} rejected, 0 with holes' not in log:
            raise ValueError((set(bad)-errors, log[:800]))
    print(f'{len(certs)} linked spill pairs proved, {len(bad)} invalid claims rejected')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--assembler', type=Path)
    check(parser.parse_args().assembler)
