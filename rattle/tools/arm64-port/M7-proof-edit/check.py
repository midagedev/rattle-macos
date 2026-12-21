# SPDX-License-Identifier: Apache-2.0
"""Measure native contract-edit invalidation across independently rooted crates."""
from pathlib import Path
import hashlib
import os
import re
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[3]
FIX = ROOT/'tools/arm64-port/M4.3/crates'
STEPS = ['interface', 'contracts', 'theorem', 'typing']
NAMES = ('sibling', 'mylib', 'app')


def trace(log):
    observed = {name: [] for name in NAMES}
    for name, step in re.findall(r'^rattle-prove: (sibling|mylib|app): (.*)$', log, re.M):
        observed[name].append('hit' if step.startswith('proved already (') else step)
    return observed


def snapshot(work, name):
    result = {}
    for suffix in ('done', 'contracts', 'theorem', 'typing'):
        file = work/f'{name}.{suffix}'
        stat = file.stat()
        result[suffix] = (stat.st_ino, stat.st_mtime_ns, hashlib.sha256(file.read_bytes()).digest())
    return result


def check(root):
    cache = root/'cache'
    work = root/'work'
    source = os.environ.get('RATTLE_PROVE_SOURCE', ROOT)
    cmd = ['/opt/homebrew/bin/bash', ROOT/'tools/prove/rattle-prove',
           '--rattle', Path(os.environ['RATTLE_BIN']).resolve(), '--source', source,
           '--cache', cache, '--work', work, '--threads', '1',
           '--target', 'aarch64-macos', '--prove-only']
    for name in NAMES:
        folder = root/name
        shutil.copytree(FIX/('app' if name == 'app' else 'mylib'), folder)
        if name == 'sibling':
            proof = folder/'proofs/Lib.antt'
            proof.write_text(proof.read_text().replace('Rattle.mylib.', 'Rattle.sibling.'))
        cmd.append(f'{name}={folder}' + (',mylib' if name == 'app' else ''))

    lib = root/'mylib/src/lib.rt'
    original = lib.read_text()
    if original.count('result ≤ 42') != 1:
        raise ValueError('contract fixture changed')
    previous = {}
    for label, limit, plan in [
        ('initial', 42, [STEPS, STEPS, STEPS]),
        ('unchanged', 42, [['hit'], ['hit'], ['hit']]),
        ('weaker', 43, [['hit'], STEPS, STEPS]),
        ('false', 41, [['hit'], STEPS[:3], []]),
        ('restore', 43, [['hit'], STEPS, ['hit']]),
    ]:
        if label != 'unchanged':
            lib.write_text(original.replace('result ≤ 42', f'result ≤ {limit}'))
        result = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True)
        log = result.stdout
        expected = dict(zip(NAMES, plan))
        rejected = label == 'false'
        if result.returncode != int(rejected) or trace(log) != expected:
            raise ValueError(f'{label} expected {expected} but saw {trace(log)}\n{log[-2000:]}')
        if label != 'initial' and 'rattle-prove: logic: logic' in log:
            raise ValueError('checked logic reran')
        if rejected:
            if ('goal does not follow' not in log or 'the theorem step of mylib failed' not in log
                    or (work/'mylib.done').exists() or (work/'mylib.typing').exists()):
                raise ValueError(f'false contract did not fail cleanly\n{log[-2000:]}')
        for name, steps in expected.items():
            if rejected and name == 'mylib':
                continue
            current = snapshot(work, name)
            if steps != STEPS and current != previous[name]:
                raise ValueError(f'{label} rewrote {name}')
            if label in ('weaker', 'restore') and name in ('mylib', 'app'):
                same_key = current['done'][2] == previous[name]['done'][2]
                if same_key != (label == 'restore'):
                    raise ValueError(f'{label} unexpected {name} key')
            previous[name] = current
        print(label, trace(log), flush=True)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
