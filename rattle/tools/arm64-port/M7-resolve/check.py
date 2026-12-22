# SPDX-License-Identifier: Apache-2.0
"""Check the machine witnesses in isolation, including deliberately broken proofs."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'M7-mir-step'))
from boundary import item_id
from test_boundary import MAIN, NEXT


def main():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        config = json.loads((HERE / 'antt-project.json').read_text())
        config['mounts'] = {k: str((HERE / v).resolve()) for k, v in config['mounts'].items()}
        (root / 'antt-project.json').write_text(json.dumps(config))
        target = root / 'src/Lib.antt'
        target.parent.mkdir()
        source = (HERE / 'src/Lib.antt').read_text()
        for key, name, raw in [('main-id', b'app::main', MAIN), ('next-id', b'mylib::next', NEXT)]:
            code = int.from_bytes(raw, 'little')
            if item_id(name) != raw or f'{key} = 0x{code:016X}' not in source:
                raise ValueError(name)
        target.write_text(source)
        cmd = [os.environ['ANTT'], 'check', '-j', '1', '--no-advice', 'src/Lib.antt']
        subprocess.run(cmd + ['--no-cache'], cwd=root, timeout=240, check=True)
        cases = [
            ('cond (eqb id a) (some f)', 'cond (eqb id a) (some g)', 'lookup'),
            ('(eqb id b) (some g)', '(eqb id b) none', 'lookup'),
            ('frame = reserving true', 'frame = reserving false', 'main-enter'),
            ('(waiting body) (k ∷ stack)', '(waiting body) stack', 'calling'),
            ('(halted (aborted stack_overflow) [])', '(halted faulted [])', 'overflow-step'),
            ('[ before ] (world m) 0 before', '[ before ] (world m) 1 before', 'calling'),
            ('(at m (ret v) (k ∷ stack)) (at m (ret v) stack)',
             '(at m (ret v) (k ∷ stack)) (at m (ret v) (k ∷ stack))', 'return-step'),
            ('main-id next-id 41 false', 'main-id main-id 41 false', 'example'),
            ('(returned (int u8 (pos 42)))', '(returned (int u8 (pos 43)))', 'example'),
            ('next-id 255 false 1', 'next-id 254 false 1', 'too-large'),
            ('next-id 0 true 1', 'next-id 0 false 1', 'too-small'),
        ]
        for old, new, theorem in cases:
            if old not in source:
                raise ValueError(old)
            # Keep the program in each concrete statement and its witness in sync.
            count = 2 if old.startswith(('main-id ', 'next-id ')) else 1
            if count == 2 and source.count(old) != count:
                raise ValueError(old)
            target.write_text(source.replace(old, new, count))
            result = subprocess.run(cmd, cwd=root, text=True, capture_output=True, timeout=120)
            output = result.stdout + result.stderr
            if result.returncode != 1 or f'in `{theorem}`' not in output:
                raise ValueError(old, output[:700])
            print('Rejected', theorem, new)


if __name__ == '__main__':
    main()
