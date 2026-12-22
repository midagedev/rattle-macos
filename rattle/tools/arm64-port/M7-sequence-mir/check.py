# SPDX-License-Identifier: Apache-2.0
"""Recheck a retained validator portable project without changing its files."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from sequence_mir import manifest, render


def check(root, name, fail=None):
    cmd = ['nice', '-n', '10', os.getenv('ANTT', 'antt'), 'check', '-j', '1', '--no-advice']
    if not fail:
        cmd.append('--no-cache')
    proc = subprocess.run(cmd + ['src/' + name + '.antt'], cwd=root, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    text = proc.stdout
    if fail:
        if proc.returncode <= 0 or fail not in text or 'TypeMismatch' not in text:
            raise RuntimeError(text[:2000])
    elif proc.returncode or '0 rejected, 0 with holes' not in text:
        raise RuntimeError(text[:2000])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('verdict', type=Path)
    parser.add_argument('project', type=Path)
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--mutations', action='store_true')
    args = parser.parse_args()
    data = args.verdict.read_bytes()
    proposal = json.loads(args.manifest.read_text()) if args.manifest else manifest(data)
    modules = render(data, json.loads((args.project / 'report.json').read_text()), proposal)
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        src = work / 'src'
        shutil.copytree(args.project / 'src', src)
        shutil.copyfile(args.project / 'antt-project.json', work / 'antt-project.json')
        lib = src / 'Lib.antt'
        lib.write_text(''.join(f'pub mod {k}\n' for k in modules) + lib.read_text())
        for key, text in modules.items():
            (src / (key + '.antt')).write_text(text)
        check(work, 'SequenceRun')
        print(f"{len(proposal['calls'])} calls checked, including full portable execution")
        if args.mutations:
            for name, before, after, failed in [
                ('SequenceProof', '[ 4, dst, 0 ]', '[ 4, flag, 0 ]', 'exact-entry'),
                ('SequenceProof', 'packet 1 (fail t)', 'packet 2 (fail t)', 'exact-entry'),
                ('SequenceProof', 'packet 1 [ 12, 1 ]', 'packet 1 [ 12, 0 ]', 'exact-entry'),
                ('SequenceProof', 'n + 3))', 'n + 4))', 'references'),
                ('SequenceMir', 'success = 0', 'success = 1', 'exact-entry'),
                ('SequenceMir', 'expected = 42;', 'expected = 43;', 'exact-entry'),
                ('SequenceMir', 'args = [ 41 ]', 'args = [ 40 ]', 'exact-entry'),
                ('SequenceMir', 'pos = 12563;', 'pos = 12564;', 'bound-calls'),
                ('SequenceRun', '(copy dst)', '(copy flag)', 'slots'),
            ]:
                if before not in modules[name]:
                    raise ValueError(f'--mutations needs the full matrix fixture for {before}')
                file = src / (name + '.antt')
                file.write_text(modules[name].replace(before, after, 1))
                check(work, 'SequenceRun' if name == 'SequenceRun' else 'SequenceProof', failed)
                file.write_text(modules[name])
            print('9 negative controls rejected')


if __name__ == '__main__':
    main()
