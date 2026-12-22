# SPDX-License-Identifier: Apache-2.0
"""Check the generic table lemma independently of the native project."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

from verdict_link import HERE


def main():
    base = HERE.parents[2] / 'logic/guarantees'
    cfg = json.loads((base / 'antt-project.json').read_text())
    cfg['name'] = 'VerdictTables'
    cfg['mounts'] = {k: str((base / v).resolve()) for k, v in cfg['mounts'].items()}
    cfg['mounts']['RattleGuarantees'] = str(base)
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        (root / 'antt-project.json').write_text(json.dumps(cfg))
        path = root / 'src/Lib.antt'
        path.parent.mkdir()
        source = (HERE / 'Tables.antt').read_text()
        path.write_text(source)
        cmd = [os.environ['ANTT'], 'check', '-j', '1', '--no-advice', '--no-cache', path]
        subprocess.run(cmd, check=True)
        path.write_text(source.replace('calls units)).functions', 'calls [])).functions'))
        bad = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if bad.returncode != 1 or 'in `relink-functions`' not in bad.stdout:
            raise ValueError(bad.stdout[:500])


if __name__ == '__main__':
    main()
