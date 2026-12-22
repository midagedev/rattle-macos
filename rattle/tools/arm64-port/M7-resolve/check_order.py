# SPDX-License-Identifier: Apache-2.0
"""Check the contract/execution link equality independently of any target."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent


def main():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        base = HERE.parents[2] / 'logic/contracts'
        cfg = json.loads((base / 'antt-project.json').read_text())
        cfg['name'] = 'A64LinkOrder'
        cfg['mounts'] = {k: str((base / v).resolve()) for k, v in cfg['mounts'].items()}
        cfg['mounts']['RattleContracts'] = str(base)
        (root / 'antt-project.json').write_text(json.dumps(cfg))
        path = root / 'src/Lib.antt'
        path.parent.mkdir()
        source = (HERE / 'LinkOrder.antt').read_text()
        path.write_text(source)
        cmd = [os.environ['ANTT'], 'check', '-j', '1', '--no-advice', 'src/Lib.antt']
        subprocess.run(cmd + ['--no-cache'], cwd=root, timeout=300, check=True)
        for old, new, theorem in [('xs ++ ys', 'ys ++ xs', 'append'),
                                  ('pick c ++ flatten pick cs', 'flatten pick cs ++ pick c', 'ordered'),
                                  ('statics = c.statics', 'statics = []', 'same-tables')]:
            if source.count(old) != 1:
                raise ValueError(old)
            path.write_text(source.replace(old, new))
            p = subprocess.run(cmd, cwd=root, text=True, capture_output=True, timeout=180)
            if p.returncode != 1 or f'in `{theorem}`' not in p.stdout + p.stderr:
                raise ValueError(theorem, (p.stdout + p.stderr)[:600])
            print('Rejected', new, 'in', theorem)


if __name__ == '__main__':
    main()
