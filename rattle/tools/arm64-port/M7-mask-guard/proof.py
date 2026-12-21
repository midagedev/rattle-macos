# SPDX-License-Identifier: Apache-2.0
"""Replay the admission theorems and reject altered admission claims."""
import json
import os
from pathlib import Path
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent


def main():
    cmd = [os.environ['ANTT'], 'check', '-j', '1', '--no-cache', '--no-advice']
    source = HERE/'src/Lib.antt'
    subprocess.run([*cmd, source], check=True, timeout=600)
    # Each mutated word would be admitted if the corresponding check vanished.
    bad = {'rd-reserved': 0x12000012, 'rn-reserved': 0x12000240,
           'w-with-n': 0x12400000, 'ands': 0x72000000, 'ones': 0x12007C00,
           'no-element': 0x1200FC00, 'size-one': 0x1200F800}
    project = json.loads((HERE/'antt-project.json').read_text())
    project['mounts'] = {k: str((HERE/v).resolve()) for k, v in project['mounts'].items()}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'antt-project.json').write_text(json.dumps(project))
        path = root/'src/Lib.antt'
        path.parent.mkdir()
        path.write_text(source.read_text() + ''.join(
            f'\npub {name} : guard {word} ≡ true\n{name} = refl\n'
            for name, word in bad.items()))
        run = subprocess.run([*cmd, path], capture_output=True, text=True, timeout=600)
        log = run.stdout + run.stderr
        missed = [name for name in bad if f'in `{name}`' not in log]
        if run.returncode != 1 or missed:
            raise ValueError((missed, log[:1500]))
    print(f'Rejected all {len(bad)} invalid guard claims')


if __name__ == '__main__':
    main()
