# SPDX-License-Identifier: Apache-2.0
"""Check the sequence proof and optional real entry fixture."""
import argparse
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

from two_calls import HERE


def evidence(exe):
    boundary = runpy.run_path(str(HERE.parent / 'M7-mir-step/boundary.py'))
    verdict = exe.with_name(exe.name + '.build') / 'prove' / (exe.name + '.mir')
    _, entry, items = boundary['read_program'](verdict.read_bytes())
    target = boundary['item_id'](b'mylib::next')
    if entry != boundary['item_id'](b'driver::main'):
        raise ValueError('unexpected entry ID')
    for key, label in [(entry, b'driver::main'), (target, b'mylib::next')]:
        if items[key][:2] != ('function', label):
            raise ValueError('expected named function')
    top = ", ".join(map(str, items[entry][2]))
    child = ", ".join(map(str, items[target][2]))
    payload = (HERE.parent / 'M7-mir-step/Payload.antt').read_text()
    prefix = payload[payload.index('abbrev pub callee-prefix :'):payload.index('abbrev pub literal :')]
    subprocess.run(['codesign', '--verify', exe], check=True)
    if subprocess.run([exe], timeout=15).returncode != 42:
        raise ValueError('unexpected process result')
    return prefix + f"""
pub retained : (driver ≡ {int.from_bytes(entry, 'little')}) ×
    (next-id ≡ {int.from_bytes(target, 'little')}) ×
    (twice-packed next-id 40 ≡ [ {top} ]) ×
    ((callee-prefix ++ to_le_bytes w64 1 ++ [ 13, 0, 1 ]) ≡ [ {child} ])
retained = (refl, refl, refl, refl)
"""


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('exe', type=Path, nargs='?')
    cli.add_argument('--mutations', action='store_true')
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        cfg = json.loads((HERE / 'antt-project.json').read_text())
        cfg['mounts'] = {key: str((HERE / path).resolve()) for key, path in cfg['mounts'].items()}
        (root / 'antt-project.json').write_text(json.dumps(cfg))
        file = root / 'src/Lib.antt'
        file.parent.mkdir()
        source = (HERE / 'src/Lib.antt').read_text()
        if args.exe:
            source += '\n' + evidence(args.exe.resolve(strict=True))
        file.write_text(source)
        cmd = [os.environ.get('ANTT', 'antt'), 'check', '--no-cache', '--no-advice', '-j', '1', file]
        subprocess.run(cmd, check=True)
        if args.mutations:
            cases = [
                ('40 false 1 41 42', '40 false 1 40 42', 'example'),
                ('(returned (byte 42))', '(returned (byte 43))', 'example'),
            ]
            if args.exe:
                cases.append(('twice-packed next-id 40 ≡', 'twice-packed next-id 41 ≡', 'retained'))
            for old, new, theorem in cases:
                if source.count(old) != 1:
                    raise ValueError(f'ambiguous mutation {old}')
                file.write_text(source.replace(old, new))
                bad = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                if bad.returncode != 1 or f'in `{theorem}`' not in bad.stdout:
                    raise ValueError(bad.stdout[:500])
                print('Rejected', new)


if __name__ == '__main__':
    main()
