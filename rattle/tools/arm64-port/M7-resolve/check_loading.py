# SPDX-License-Identifier: Apache-2.0
"""Check ordered declaration headers and transfer a prior load witness."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from check_lookup import HERE, pages_source, project


def stage(root, data):
    src, groups, offsets = project(root, data)
    cfg = root / 'antt-project.json'
    config = json.loads(cfg.read_text())
    guarantees = HERE.parents[2] / 'logic/guarantees'
    config['mounts'].update(A64Resolve=str(HERE), RattleGuarantees=str(guarantees),
                            RattleTypeCheck=str(guarantees / 'typecheck'))
    cfg.write_text(json.dumps(config))
    for name in ('Inventory.antt', 'Loading.antt'):
        shutil.copyfile(HERE / name, src / name)
    rows, statics = [], []
    counts = Counter()
    for ident, (kind, label, _, start) in offsets.items():
        if kind != 'declaration':
            continue
        stop = start + int.from_bytes(data[start - 4:start], 'little')
        tag = data[start]
        flag = data[stop - 1] if tag == 3 else 0
        if tag > 3 or flag > 1:
            raise ValueError('unsupported declaration header')
        rows.append(f"({int.from_bytes(ident, 'little')}, {tag}, {flag})")
        counts[tag] += 1
        if tag == 3:
            statics.append((label, start, stop))
    if len(statics) < 2:
        raise ValueError('need two static declarations for the order mutation')
    (src / 'Lib.antt').write_text(f'''pub mod Pages
pub mod Directory
pub mod Lookup
pub mod Loading
pub mod Inventory
from std.List use List, [], ◌∷◌
from std.Bool use true
from std.Path use ◌≡◌, refl
from Prim.Native.Nat use ℕ
from RattleDenotation.Program use Program
from RattleLanguage.Syntax use Function
from RattleGuarantees.Verified use LoadsAlone
from Validate.Directory use Groups, complete
from Validate.Lookup use bundle
from Validate.Inventory use positions, inventory
from Validate.Loading use transfer

abbrev pub groups : Groups
groups = {groups}

pub checked : complete groups ≡ true
checked = refl

pub declared : inventory (positions groups) ≡ [ {", ".join(rows)} ]
declared = refl

pub reloaded : (decode : List ℕ → Function) (base : Program) →
    LoadsAlone base → LoadsAlone (bundle decode base groups)
reloaded decode base = transfer base (bundle decode base groups) refl refl
''')
    print('Header candidates by tag', dict(sorted(counts.items())), flush=True)
    print('Ordered static candidates', [s[0].decode() for s in statics], flush=True)
    return src, statics, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mir', type=Path, required=True)
    data = parser.parse_args().mir.read_bytes()
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        src, statics, rows = stage(root, data)
        cmd = [os.environ['ANTT'], 'check', '-j', '1', '--no-advice', 'src/Lib.antt']
        subprocess.run(cmd + ['--no-cache'], cwd=root, timeout=240, check=True)

        def reject(proof, reason):
            result = subprocess.run(cmd, cwd=root, text=True, capture_output=True, timeout=180)
            if result.returncode != 1 or f'in `{proof}`' not in result.stdout + result.stderr:
                raise ValueError(proof, (result.stdout + result.stderr)[:600])
            print('Rejected', reason, flush=True)

        _, start, stop = statics[0]
        for offset, reason in ((start, 'thread-local tag'), (start + 1, 'inner ID'),
                               (stop - 1, 'writable flag')):
            changed = bytearray(data)
            changed[offset] ^= 1
            (src / 'Pages.antt').write_text(pages_source(changed))
            reject('declared', reason)
        (src / 'Pages.antt').write_text(pages_source(data))
        lib = src / 'Lib.antt'
        original = lib.read_text()
        before = ', '.join(rows)
        i, j = [k for k, row in enumerate(rows) if ', 3, ' in row][:2]
        rows[i], rows[j] = rows[j], rows[i]
        lib.write_text(original.replace(before, ', '.join(rows)))
        reject('declared', 'swapped static declarations')
        lib.write_text(original)
        loading = src / 'Loading.antt'
        loading.write_text(loading.read_text().replace('from std.Bool use Bool',
                           'from std.Bool use Bool\nfrom std.List use []').replace(
                               'functions = fs', 'functions = fs; statics = []'))
        reject('unchanged', 'clearing all statics')


if __name__ == '__main__':
    main()
