# SPDX-License-Identifier: Apache-2.0
"""Recheck a retained validator portable project without changing its files."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from sequence_mir import manifest, render, PORT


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
        config = json.loads((args.project / 'antt-project.json').read_text())
        for name, folder in [('A64Resolve', 'M7-resolve'),
                             ('RattleMemory', '../../logic/semantics/memory'),
                             ('RattleMachine', '../../logic/semantics/machine'),
                             ('RattleGuarantees', '../../logic/guarantees'),
                             ('RattleTypeCheck', '../../logic/guarantees/typecheck')]:
            config['mounts'][name] = str((PORT / folder).resolve())
        (work / 'antt-project.json').write_text(json.dumps(config))
        for name in ['Invariant', 'Initial', 'Results', 'One']:
            text = (PORT / 'M7-unique-return/src' / (name + '.antt')).read_text()
            modules['Unique' + name] = text.replace('A64UniqueReturn.', 'Validate.Unique')
        exit_claim = (PORT / 'M7-exit-claim/src/Lib.antt').read_text()
        modules['ExitClaim'] = exit_claim.replace('A64UniqueReturn.', 'Validate.Unique')
        if not (src / 'Lookup.antt').exists():
            modules['Lookup'] = (PORT / 'M7-resolve/Lookup.antt').read_text()
        lib = src / 'Lib.antt'
        lib.write_text(''.join(f'pub mod {k}\n' for k in modules) + lib.read_text())
        for key, text in modules.items():
            (src / (key + '.antt')).write_text(text)
        check(work, 'SequenceClaim')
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
                ('SequenceEnter', '(key 4)', '(key 5)', 'found'),
                ('SequencePath', 'actions [] = 2', 'actions [] = 1', 'follow'),
                ('SequenceClaim', 'CanReturn p (key 4) success', 'CanReturn p (key 4) 1', 'certify'),
            ]:
                if before not in modules[name]:
                    raise ValueError(f'--mutations needs the full matrix fixture for {before}')
                file = src / (name + '.antt')
                file.write_text(modules[name].replace(before, after, 1))
                check(work, 'SequenceProof' if name == 'SequenceMir' else name, failed)
                file.write_text(modules[name])
            print('12 negative controls rejected')


if __name__ == '__main__':
    main()
