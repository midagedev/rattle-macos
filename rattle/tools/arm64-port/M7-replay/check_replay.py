# SPDX-License-Identifier: Apache-2.0
"""Exercise the directory join in a fresh project using retained validator mounts."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import replay
from retained import load, PORT
from boundary import Reader, read_program

sys.path.insert(0, str(PORT / 'M7-validate'))
from check import directory
from coverage_pages import pages_source


def mutations(src, layers, wanted):
    # Corrupt the staged bytes after the Python parser and proposal builder
    # have run. The directory, counts of kept rows and other layers stay fixed.
    path = src / 'Replay.antt'
    text = path.read_text()
    first = layers[0].data
    reader = Reader(first)
    if reader.count() != 1 or len(first) > 256:
        raise ValueError('mutation fixture needs a single small entry function')
    key = reader.take(8)
    reader.take(reader.count())
    reader.take(4)

    def alter(i, pos, replacement):
        data = layers[i].data
        original = data[:256]
        changed = original[:pos] + replacement + original[pos + len(replacement):]
        old, new = (hex(int.from_bytes(block, 'little')) for block in (original, changed))
        if old == new or text.count(old) != 1:
            raise ValueError('ambiguous fixture mutation')
        return text.replace(old, new)

    yield 'body', path, alter(0, reader.pos, bytes([first[reader.pos] ^ 1])), 'checked-0'
    yield 'identity', path, alter(0, 1, bytes([key[0] ^ 1])), 'checked-0'
    yield 'name', path, alter(0, 10, bytes([first[10] ^ 1])), 'checked-0'
    yield 'noncanonical count', path, alter(0, 0, b'\xff\1\0\0\0'), 'checked-0'
    # Introduce a matching ID in an otherwise excluded dependency.
    i = next(i for i, row in enumerate(layers) if row.path.name == 'alloc.theorem')
    reader = Reader(layers[i].data)
    reader.count()
    pos = reader.pos
    if reader.take(8) in wanted:
        raise ValueError('expected a filtered row')
    yield 'hidden duplicate', path, alter(i, pos, key), f'checked-{i}'
    scan = src / 'ReplayScan.antt'
    guard = f'cond (eqb x {int.from_bytes(key, "little")}) false'
    body = scan.read_text()
    line, = [s for s in body.splitlines() if s.startswith('wanted x = ')]
    yield 'filter omission', scan, body.replace(line, f'wanted x = {guard} ({line[11:]})'), 'lookup-covers'


def stage_directory(project, src):
    shutil.copyfile(project / 'antt-project.json', src.parent / 'antt-project.json')
    # A retained project may predate extended labels. Reuse the shared page
    # operations but exercise the directory implementation under test.
    generated = (project / 'src/Directory.antt').read_text()
    operations = generated[generated.index('abbrev pub same :'):generated.index('abbrev pub byte :')]
    template = (PORT / 'M7-validate/Directory.antt').read_text()
    (src / 'Directory.antt').write_text(template.replace('PAGE_OPERATIONS', operations))


def check(project, verdict, src, negative):
    data = verdict.read_bytes()
    groups, indexed = directory(data)
    stage_directory(project, src)
    (src / 'Pages.antt').write_text(pages_source(data))
    names = replay.stage(src, verdict.parent, data, groups)
    modules = ''.join(f'pub mod {name}\n' for name in ['Pages', 'Directory', *names])
    (src / 'Lib.antt').write_text(modules + f"""from Validate.Directory use Groups, complete
from Validate.Replay use backed, backed-ok
from std.List use [], ◌∷◌
from std.Path use ◌≡◌, refl
from std.Bool use true

abbrev pub groups : Groups
groups = {groups}

pub verified-index : complete groups ≡ true
verified-index = refl

pub proved-replay : backed groups ≡ true
proved-replay = backed-ok verified-index
""")
    cmd = [os.environ.get('ANTT', 'antt'), 'check', '--no-cache', '-j', '1', '--step-limit', '10000000']
    subprocess.run([*cmd, 'src/Lib.antt'], cwd=src.parent, check=True)
    print(f'Checked all {len(indexed)} indexed records', flush=True)
    if negative:
        layers = load(verdict.parent)
        for label, path, changed, theorem in mutations(src, layers, read_program(data)[2]):
            old = path.read_text()
            try:
                path.write_text(changed)
                result = subprocess.run([*cmd, '--no-advice', 'src/Replay.antt'], cwd=src.parent,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                if result.returncode != 1 or not any('TypeMismatch:' in line and f'in `{theorem}`' in line
                                                     for line in result.stdout.splitlines()):
                    raise ValueError(f'{label} did not fail at {theorem}\n{result.stdout[:1200]}')
                print(f'Rejected {label} at {theorem}', flush=True)
            finally:
                path.write_text(old)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path, help='directory retained with M7-validate --work')
    parser.add_argument('verdict', type=Path, help='proof-driver verdict beside objects.tsv')
    parser.add_argument('--mutations', action='store_true', help='run controls for the M7-validate entry fixture')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / 'src'
        src.mkdir()
        check(args.project, args.verdict, src, args.mutations)


if __name__ == '__main__':
    main()
