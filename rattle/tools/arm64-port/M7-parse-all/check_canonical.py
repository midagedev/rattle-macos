# SPDX-License-Identifier: Apache-2.0
"""Regression test for the 347-row validator fixture. Run in a private workspace."""
import argparse
import json
import os
from pathlib import Path
import runpy
import tempfile

import canonical


def reject(call, expected):
    try:
        call()
    except ValueError as exc:
        if expected in str(exc):
            return
        raise
    raise ValueError(f'expected refusal containing {expected}')


def test(project, data, work, checker):
    result = canonical.verify(project, data, work, checker)
    root = work / 'canonical'
    manifest = json.loads((root / 'manifest.json').read_text())
    if ((result['functions'], result['declarations']) != (297, 50)
            or manifest['files'] != canonical.fingerprint(root)):
        raise ValueError('wrong entry fixture or unsealed sources')
    src = root / 'src'
    output = (root / 'check.log').read_text()
    lines = output.splitlines()
    for bad in ('\n'.join(lines[1:]), output.replace('0 with holes', '1 with holes', 1),
                output.replace('0 rejected', '1 rejected', 1), output + '\n' + lines[0]):
        reject(lambda: canonical.admissions(src, bad), 'missing clean proof result')

    # The caller begins at 14. Its return type has an integer tag that the
    # total parser maps to 0 even when given tag 255. Keep the checksum valid.
    boundary = runpy.run_path(str(canonical.HERE.parent / 'M7-mir-step/boundary.py'))
    reader = boundary['Reader'](data)
    reader.take(22)
    reader.take(reader.count())
    if reader.number(4) != 58 or reader.take(5) != bytes([0, 0, 0, 6, 0]):
        raise ValueError('expected the original caller fixture')
    changed = data[:reader.pos - 1] + bytes([255]) + data[reader.pos:-8]
    changed += boundary['checksum'](changed)
    reject(lambda: canonical.inputs(project, changed), 'portable pages differ')
    clone = work / 'altered'
    (clone / 'src').mkdir(parents=True)
    files, _ = canonical.inputs(project, data)
    for key, value in files.items():
        (clone / key).write_bytes(value)
    (clone / 'src/Lib.antt').write_bytes((project / 'src/Lib.antt').read_bytes())
    pages = runpy.run_path(str(canonical.HERE.parent / 'M7-execution/coverage_pages.py'))
    (clone / 'src/Pages.antt').write_text(pages['pages_source'](changed))
    reject(lambda: canonical.verify(clone, changed, clone, checker), 'canonical MIR check failed')
    log = (clone / 'canonical/check.log').read_text()
    if 'TypeMismatch: in `strict-14`' not in log or (clone / 'canonical/manifest.json').exists():
        raise ValueError('wrong refusal or invalid sources sealed')
    print('347 rows checked. Rejected four admission faults, changed pages and invalid caller tag.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    parser.add_argument('verdict', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        test(args.project, args.verdict.read_bytes(), Path(work), os.environ.get('ANTT', 'antt'))
