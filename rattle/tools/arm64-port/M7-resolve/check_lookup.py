# SPDX-License-Identifier: Apache-2.0
"""Check lookup on a whole-program .mir with a direct u8 entry and its child."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'M7-validate'))
from check import directory, excerpt, pages_source
from test_boundary import verdict


def project(root, data):
    groups, offsets = directory(data)
    config = json.loads((HERE / 'antt-project.json').read_text())
    config['name'] = 'Validate'
    config['mounts']['RattleLemmas'] = '../../../compiler/lemmas'
    config['mounts']['Rattle.base'] = str(root / 'base')
    config['mounts'] = {k: str((HERE / v).resolve()) for k, v in config['mounts'].items()}
    (root / 'antt-project.json').write_text(json.dumps(config))
    base = root / 'base/src'
    (base / 'specs').mkdir(parents=True)
    (base / 'Lib.antt').write_text('pub mod specs\n')
    (base / 'specs.antt').write_text('pub mod Text\npub mod Item\n')
    for fn in ('Item.antt', 'Text.antt'):
        shutil.copyfile(HERE.parents[2] / 'compiler/base/specs' / fn, base / 'specs' / fn)
    (base.parent / 'antt-project.json').write_text(json.dumps({
        'name': 'ValidationBase',
        'mounts': {'Rattle.base': '.', 'std': config['mounts']['std']},
        'native-extensions': config['native-extensions'],
    }))
    src = root / 'src'
    src.mkdir()
    cover = 'M7-execution/Coverage.antt'
    page = '\n'.join([
        excerpt(cover, 'abbrev pub same :', '-- SHARED DECODERS'),
        excerpt(cover, 'abbrev pub page :', 'abbrev pub accepted :'),
        excerpt(cover, 'abbrev pub page-sizes :', 'abbrev pub stream :'),
        excerpt(cover, 'abbrev pub trailer :', '-- GROUPS'),
        excerpt('M7-execution/Wire.antt', 'abbrev pub absent-id :', 'abbrev pub prefix-ids :'),
    ])
    template = (HERE.parent / 'M7-validate/Directory.antt').read_text()
    (src / 'Directory.antt').write_text(template.replace('PAGE_OPERATIONS', page))
    (src / 'Pages.antt').write_text(pages_source(data))
    shutil.copyfile(HERE / 'Lookup.antt', src / 'Lookup.antt')
    return src, groups, offsets


def stage(root, data):
    src, groups, offsets = project(root, data)
    _, _, pos, start = offsets[data[4:12]]
    _, _, child, _ = offsets[data[start + 30:start + 38]]
    if pos == child or int.from_bytes(data[start - 4:start], 'little') != 58:
        raise ValueError('expected the 58-byte direct caller and a separate callee')
    (src / 'Lib.antt').write_text(f'''pub mod Pages
pub mod Directory
pub mod Lookup
from Prim.Native.Nat use ℕ
from std.List use List, [], ◌∷◌
from std.Bool use true
from std.Path use ◌≡◌, refl
from std.Option use some
from RattleDenotation.Program use Program
from RattleLanguage.Syntax use Function
from RattleLemmas.Digits use read_le
from RattleLemmas.Widths use w64
from Validate.Directory use Groups, complete, body
from Validate.Lookup use key, bundle, resolved

abbrev pub groups : Groups
groups = {groups}

pub checked : complete groups ≡ true
checked = refl

pub entry : (decode : List ℕ → Function) (base : Program) →
    (bundle decode base groups).functions (key 4) ≡ some (decode (body {pos}))
entry decode base = resolved decode base groups (key 4) {pos} _ checked refl refl refl

pub child : (decode : List ℕ → Function) (base : Program) →
    let id = read_le w64 (body {pos}) 30 in
    (bundle decode base groups).functions id ≡ some (decode (body {child}))
child decode base = resolved decode base groups (read_le w64 (body {pos}) 30) {child} _ checked refl refl refl
''')
    print(f'Checked directory candidates for {len(offsets)} records, entry at {pos}, child at {child}', flush=True)
    # Apply the edits after staging so the kernel sees the original proposed
    # directory and the changed bytes, without a Python checksum rejection.
    cases = [(4, child, 'entry'), (start + 30, pos, 'child'), (child, pos, 'checked')]
    decl = next((pos for kind, _, pos, _ in offsets.values() if kind == 'declaration'), None)
    if decl is not None:
        cases.append((decl, child, 'checked'))
    return src, cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mir', type=Path)
    args = parser.parse_args()
    data = args.mir.read_bytes() if args.mir else verdict()
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        src, cases = stage(root, data)
        cmd = [os.environ['ANTT'], 'check', '-j', '1', '--no-advice', 'src/Lib.antt']
        subprocess.run(cmd + ['--no-cache'], cwd=root, timeout=240, check=True)
        for offset, value, proof in cases:
            changed = bytearray(data)
            changed[offset:offset + 8] = data[value:value + 8]
            (src / 'Pages.antt').write_text(pages_source(changed))
            result = subprocess.run(cmd, cwd=root, text=True, capture_output=True, timeout=180)
            if result.returncode != 1 or f'in `{proof}`' not in result.stdout + result.stderr:
                raise ValueError(proof, (result.stdout + result.stderr)[:600])
            print(f'Rejected ID mutation at {offset} in {proof}')


if __name__ == '__main__':
    main()
