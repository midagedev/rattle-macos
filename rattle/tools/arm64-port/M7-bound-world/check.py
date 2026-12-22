# SPDX-License-Identifier: Apache-2.0
"""Check plan preservation in a disposable portable validator project."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from runpy import run_path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
PORT = HERE.parent


def render():
    return {'BoundWorld': (HERE / 'BoundWorld.antt').read_text()}


def stage(portable, exe, root):
    subprocess.run(['codesign', '--verify', exe], check=True)
    report = json.loads((portable / 'report.json').read_text())
    top = report['entry']
    leaf = next(r for r in report['functions'] if r['name'] == top['callee'])
    proof = exe.with_name(exe.name + '.build') / 'prove'
    binary = exe.read_bytes()
    verdict = (proof / (exe.name + '.mir')).read_bytes()
    pages = run_path(str(PORT / 'M7-execution/coverage_pages.py'))['pages_source']
    if (hashlib.sha256(binary).hexdigest() != report['executable_sha256']
            or hashlib.sha256(verdict).hexdigest() != report['verdict_sha256']
            or (portable / 'src/Image.antt').read_text() != pages(binary)
            or (portable / 'src/Pages.antt').read_text() != pages(verdict)):
        raise ValueError('portable validator and proof inputs differ')
    layout = run_path(str(PORT / 'M7-rto-layout/check.py'))
    stubs = run_path(str(PORT / 'M7-startup-stubs/check.py'))
    objects = run_path(str(PORT / 'M7-rto-call/check.py'))
    if not layout['supports'](binary, proof, top, leaf) or not stubs['supports'](binary):
        raise ValueError('unsupported image')
    src = root / 'src'
    shutil.copytree(portable / 'src', src)
    shutil.copyfile(portable / 'antt-project.json', root / 'antt-project.json')
    modules = objects['render_checked'](proof, top, leaf)
    modules.update(layout['render'](proof, top, leaf))
    modules.update(layout['render_recipes']())
    modules.update(stubs['render'](binary))
    modules.update(render())
    for name, text in modules.items():
        (src / (name + '.antt')).write_text(text)
    (src / 'Lib.antt').write_text(''.join(f'pub mod {p.stem}\n' for p in sorted(src.glob('*.antt'))
                                          if p.stem != 'Lib'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('portable', type=Path)
    parser.add_argument('exe', type=Path)
    parser.add_argument('--mutations', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(suffix='.noindex') as temp:
        root = Path(temp)
        stage(args.portable.resolve(), args.exe.resolve(), root)
        cmd = [os.environ['ANTT'], 'check', '-j', '1', '--no-advice', '--no-cache', 'src/BoundWorld.antt']
        good = subprocess.run(cmd, cwd=root, capture_output=True, text=True)
        log = good.stdout + good.stderr
        print(log, end='', flush=True)
        if good.returncode or '24 declaration(s) admitted, 0 rejected, 0 with holes' not in log:
            raise ValueError('missing completed proof')
        if args.mutations:
            controls = (HERE / 'Reject.antt').read_text()
            targets = re.findall(r'^pub (wrong-[-a-z]+) :', controls, re.M)
            with (root / 'src/BoundWorld.antt').open('a') as handle:
                handle.write('\n' + controls)
            bad = subprocess.run(cmd, cwd=root, capture_output=True, text=True)
            log = bad.stdout + bad.stderr
            if (bad.returncode != 1 or len(targets) != 6
                    or '24 declaration(s) admitted, 6 rejected, 0 with holes' not in log
                    or any(f'in `{name}`' not in log for name in targets)):
                raise ValueError(log)
            print('Rejected', ', '.join(targets))


if __name__ == '__main__':
    main()
