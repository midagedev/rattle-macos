# SPDX-License-Identifier: Apache-2.0
"""Check rejection of wrong row, branch address, and continuation in a staged project."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


def check(work):
    with TemporaryDirectory(suffix='.noindex') as tmp:
        root = Path(tmp)
        shutil.copytree(work/'src', root/'src')
        shutil.copyfile(work/'antt-project.json', root/'antt-project.json')
        path = root/'src/SequenceArmMapped.antt'
        text = path.read_text()
        cmd = [os.environ.get('ANTT', 'antt'), 'check', '-j', '1', '--no-advice',
               'src/SequenceArmMapped.antt']
        subprocess.run(cmd, cwd=root, check=True)
        for name, old, new, goal in [
            ('wrong root', 'entry-pos ≡ root.at', 'entry-pos + 1 ≡ root.at', 'indexed'),
            ('wrong target', 't.pc ≡ b.pc', 't.pc ≡ b.pc + 4', 'indexed'),
            ('missing slide', 'branch (pc + z)', 'branch pc', 'relocated'),
            ('wrong LR', 'pc + z + offset pc b + 4', 'pc + z + offset pc b + 8', 'relocated'),
        ]:
            if text.count(old) != 1:
                raise ValueError('missing mutation '+name)
            path.write_text(text.replace(old, new))
            proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True)
            if proc.returncode != 1 or f'in `{goal}`' not in proc.stdout+proc.stderr:
                raise ValueError(f'unexpected outcome for {name}: '+(proc.stdout+proc.stderr)[:512])
            print('rejected:', name)


if __name__ == '__main__':
    check(Path(sys.argv[1]).resolve())
