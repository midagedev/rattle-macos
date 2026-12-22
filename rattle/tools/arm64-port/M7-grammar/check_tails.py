# SPDX-License-Identifier: Apache-2.0
"""Run checksum tail controls against a retained M7-validate project."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from checksum_source import HERE, validator_source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path, help='directory retained with M7-validate --work')
    src = parser.parse_args().project.resolve()
    # The validator uses absolute mounts. Keep them and its checked input pages
    # in place, and stage only the modules needed by the checksum checker.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        shutil.copyfile(src / 'antt-project.json', root / 'antt-project.json')
        dst = root / 'src'
        dst.mkdir()
        for name in ('Pages.antt', 'Directory.antt'):
            shutil.copyfile(src / 'src' / name, dst / name)
        (dst / 'Integrity.antt').write_text(validator_source())
        shutil.copyfile(HERE / 'Tails.antt', dst / 'Tails.antt')
        (dst / 'Lib.antt').write_text('pub mod Pages\npub mod Directory\npub mod Integrity\npub mod Tails\n')
        subprocess.run([os.environ.get('ANTT', 'antt'), 'check', '--step-limit', '10000000',
                        '--no-cache', '-j', '1', 'src/Tails.antt'], cwd=root, check=True)


if __name__ == '__main__':
    main()
