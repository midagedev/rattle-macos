# SPDX-License-Identifier: Apache-2.0
"""Fast standalone check of run_function and the one-call protocol."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent


def main():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        config = json.loads((HERE / 'antt-project.json').read_text())
        config['mounts'] = {k: str((HERE / v).resolve()) for k, v in config['mounts'].items()}
        (root / 'antt-project.json').write_text(json.dumps(config))
        (root / 'src').mkdir()
        for path in (HERE / 'src').glob('*.antt'):
            (root / 'src' / path.name).write_bytes(path.read_bytes())
        cmd = [os.environ['ANTT'], 'check', '-j', '1', '--no-advice']
        positive = [root / 'src/Dispatch.antt', root / 'src/Leaves.antt', root / 'src/Wide.antt', root / 'src/Binary.antt']
        for source in positive:
            subprocess.run(cmd + ['--no-cache', source.relative_to(root)], cwd=root, timeout=180, check=True)
        for source, changes in zip(positive, [[
            ('function 0xB9CAE8C7B1528F83', 'function 0xB9CAE8C7B1528F82', 'run-app'),
            ('[ constant byte-ty 41 ]', '[ constant byte-ty 40 ]', 'run-app'),
            ('constant byte-ty 1)', 'constant byte-ty 2)', 'run-lib'),
            ('return (copy 1)', 'return (copy 0)', 'run-lib'),
            ('return (copy 0)', 'return (copy 1)', 'run-app'),
            ('answer-value = int u8 (pos 42)', 'answer-value = int u8 (pos 43)', 'run-lib'),
        ], [
            ('constant octet c)', 'constant octet 0)', 'agree'),
            ('copy 0) (constant', 'copy 1) (constant', 'agree'),
            ('cond minus (sub strict) (add strict)', 'cond minus (add strict) (sub strict)', 'op-typed'),
            ('return (copy 1)', 'return (copy 0)', 'agree'),
        ], [
            ('constant (Ty.int ty) c', 'constant (Ty.int ty) 0', 'agree'),
            ('binary (operation minus)', 'binary (operation false)', 'agree'),
            ('parameters = [ Ty.int ty ]', 'parameters = [ Ty.int u8 ]', 'agree'),
            ('return (copy 1)', 'return (copy 0)', 'agree'),
        ], [
            ('(copy 0) (copy 1)', '(copy 1) (copy 0)', 'agree'),
            ('(copy 0) (copy 1)', '(copy 0) (copy 0)', 'reject'),
            ('return (copy 2)', 'return (copy 1)', 'agree'),
            ('parameters = [ Ty.int ty, Ty.int ty ]', 'parameters = [ Ty.int ty ]', 'agree'),
        ]]):
            text = source.read_text()
            for old, new, failure in changes:
                if old not in text:
                    raise ValueError(old)
                source.write_text(text.replace(old, new, 1))
                result = subprocess.run(cmd + [source.relative_to(root)], cwd=root, text=True, capture_output=True, timeout=120)
                output = result.stdout + result.stderr
                if result.returncode != 1 or f'in `{failure}`' not in output:
                    raise ValueError(old, output[:800])
                print('Rejected', new, 'in', failure)
            source.write_text(text)


if __name__ == '__main__':
    main()
