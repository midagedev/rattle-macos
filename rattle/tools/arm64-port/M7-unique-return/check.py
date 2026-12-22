# SPDX-License-Identifier: Apache-2.0
"""Check the machine invariant, examples, and intentionally incorrect witnesses."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from unique import HERE


def main():
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        cfg = json.loads((HERE / 'antt-project.json').read_text())
        cfg['mounts'] = {k: str((HERE / v).resolve()) for k, v in cfg['mounts'].items()}
        (root / 'antt-project.json').write_text(json.dumps(cfg))
        src = root / 'src'
        shutil.copytree(HERE / 'src', src)
        cmd = [os.environ.get('ANTT', 'antt'), 'check', '--no-cache', '-j', '1', '--step-limit', '10000000']
        output = subprocess.run([*cmd, src], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if output.returncode:
            raise RuntimeError(output.stdout[:2000])
        total = 0
        for path in sorted(src.glob('*.antt')):
            # Lib contains module declarations only.
            if path.name == 'Lib.antt':
                continue
            match = re.search('^' + re.escape(str(path)) +
                              r': ([1-9][0-9]*) declaration\(s\) admitted, 0 rejected, 0 with holes',
                              output.stdout, re.M)
            if not match:
                raise ValueError(f'missing proof result for {path.name}')
            total += int(match[1])
        print(f'Checked {total} declarations', flush=True)
        bad = src / 'Reject.antt'
        shutil.copyfile(HERE / 'Reject.antt', bad)
        with (src / 'Lib.antt').open('a') as f:
            f.write('pub mod Reject\n')
        controls = re.findall(r'^pub (wrong-[\w-]+) :', bad.read_text(), re.M)
        refused = subprocess.run([*cmd, '--no-advice', bad], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True)
        if len(controls) != 6 or refused.returncode != 1 or not all(
                f'TypeMismatch: in `{name}`' in refused.stdout for name in controls):
            raise ValueError(refused.stdout[:1800])
        print('Rejected', ', '.join(controls))


if __name__ == '__main__':
    main()
