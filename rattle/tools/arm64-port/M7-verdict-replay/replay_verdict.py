#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Regenerate a retained native rattle-prove verdict in an empty cache."""
import argparse
from dataclasses import dataclass, replace
import hashlib
import os
from pathlib import Path
import re
import json
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / 'M7-verdict-link'))
from verdict_link import load, read_program, selected
from verdict_dependencies import need, read_modules
sys.path.pop(0)
sys.path.insert(0, str(HERE))
from verdict_inventory import audit
sys.path.pop(0)


def logic_flags(logic, work):
    # Same byte framing and source order as rattle-prove's prepare_logic.
    hashes = work / 'logic.hashes'
    flags = ['--logic-hashes', hashes]
    lines = []
    for line in (logic / 'sets').read_text().splitlines():
        name, folder = line.split()
        need(re.fullmatch('[A-Za-z0-9_-]+', name), 'invalid logic library')
        need(folder == '@table' or (folder.startswith(('antt/', 'logic/'))
                                   and '..' not in Path(folder).parts), 'invalid logic path')
        root = (logic / 'call-table' if folder == '@table' else SRC / folder) / 'src'
        files = sorted(root.rglob('*.antt'), key=str)
        need(files, 'missing logic inputs ' + name)
        blob = b''.join(p.read_bytes() + b'\0' for p in files)
        digest = hashlib.sha256(len(blob).to_bytes(8, 'little') + blob).hexdigest()
        lines.append(' '.join([name, digest, *(str(p.relative_to(root)) for p in files)]) + '\n')
        flags += ['--logic', f'{name}={root}']
    need(lines and ''.join(lines) == (logic / 'logic.hashes').read_text(),
         'logic sources differ from retained logic')
    hashes.write_text(''.join(lines))
    # Project::add_cache is read-only. The writable cache is beside --output.
    return flags + ['--checked-logic', logic / 'checked']


def run(verdict, compiler, logic, work, units):
    paths = list(dict.fromkeys(u.path for u in reversed(units)))
    depth, key, items = read_program(verdict.read_bytes())
    main = paths[-1].stem
    need(items[key][:2] == ('function', (main + '::main').encode()), 'wrong verdict entry')
    output = work / 'fresh.mir'
    need(not output.exists() and not (work / 'fresh.mir.cache').exists(), 'warm output')
    cmd = ['nice', '-n', '10', compiler, 'verdict', '--crate-name', main,
           '--output', output, '--threads', '1', '--target', 'aarch64-macos',
           *logic_flags(logic, work), '--max-type-depth', str(int.from_bytes(depth, 'little')),
           '--mir', *paths]
    print(f'Rechecking {main} from {len(paths)} theorem inputs in a fresh verdict cache', flush=True)
    subprocess.run(cmd, cwd=work, stdin=subprocess.DEVNULL, check=True)
    return output


@dataclass(frozen=True)
class Evidence:
    mir: bytes
    seals: dict
    tags: dict
    modules: dict


def snapshot(verdict, units, checker, inventory=False):
    cache = verdict.with_name(verdict.name + '.cache')
    need(verdict.is_file() and not verdict.is_symlink() and verdict.stat().st_size,
         'missing or empty verdict MIR')
    need(cache.is_dir() and not cache.is_symlink() and (cache / 'Program.oantt').is_file(),
         'missing verdict Program module')
    paths = sorted(cache.glob('*.oantt'))
    need(all(p.is_file() and not p.is_symlink() and p.stat().st_size for p in paths),
         'missing or empty generated module')
    modules = read_modules(paths, checker)
    if inventory:
        tags = audit(verdict, units, checker, modules)
    else:
        tags = {}
        selected(verdict, checker, units, tags=tags)
    seals = {name: obj['seal'] for name, obj in modules.items()}
    need('Program' in seals and all(re.fullmatch('[a-f0-9]{64}', s) for s in seals.values()),
         'expected a sealed Program and dependency modules')
    return Evidence(verdict.read_bytes(), seals, tags, {p.stem: p.read_bytes() for p in paths})


def compare(expected, fresh):
    need(fresh.mir == expected.mir, 'verdict MIR differs')
    need(fresh.seals.keys() == expected.seals.keys(), 'different generated module inventory')
    for name in ['Program', *sorted(expected.seals.keys() - {'Program'})]:
        need(fresh.seals[name] == expected.seals[name], 'different module seal: ' + name)
        need(fresh.modules[name] == expected.modules[name], 'different module bytes: ' + name)
    need(fresh.tags == expected.tags, 'different selected dependency tags')


def negative(expected, fresh, other, checker):
    mir, seals = expected.mir, expected.seals
    program = other.with_name(other.name + '.cache') / 'Program.oantt'
    stale = read_modules([program], checker)['Program']
    need(stale['seal'] != seals['Program'], 'negative test needs a different Program seal')
    need(read_program(other.read_bytes())[1] == read_program(mir)[1], 'expected same main ID')
    _, key, items = read_program(mir)
    main = items[key][1].decode().split('::')[0]
    quote = 'Quoted-' + main
    for bad, message in [
            (replace(expected, mir=mir[:-1]), 'verdict MIR differs'),
            (replace(expected, seals=dict(seals, Program=stale['seal']),
                     modules=dict(expected.modules, Program=program.read_bytes())),
             'different module seal: Program'),
            (replace(expected, seals={**seals, quote: '0'*64}), 'different module seal: ' + quote),
            (replace(expected, modules=dict(expected.modules, Program=b'')), 'different module bytes: Program'),
            (replace(expected, tags={}), 'different selected dependency tags')]:
        try:
            compare(bad, fresh)
        except ValueError as err:
            if str(err) != message:
                raise
            print('Rejected:', err)
            continue
        raise AssertionError('accepted an inconsistent verdict')


def file_hash(path):
    h = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def digest_inventory(rows):
    return hashlib.sha256(json.dumps(rows, separators=(',', ':'), sort_keys=True).encode()).hexdigest()


def inputs(compiler, logic, units, expected):
    checked = logic / 'checked'
    files = [p for p in checked.rglob('*') if not p.is_dir() or p.is_symlink()]
    need(files and all(p.is_file() and not p.is_symlink() for p in files), 'unexpected checked logic')
    need(not any(p.suffix == '.oantt' and p.stem in expected.modules for p in files),
         'verdict modules present in checked logic')
    paths = dict.fromkeys(u.path for u in reversed(units))
    return {
        'compiler_sha256': file_hash(compiler),
        'logic_hashes_sha256': file_hash(logic / 'logic.hashes'),
        'checked_logic_sha256': digest_inventory({str(p.relative_to(checked)): file_hash(p) for p in files}),
        'theorems': [{'name': path.name, 'sha256': file_hash(path)} for path in paths],
    }


def verify(verdict, compiler, logic, checker, work, *, units=None, other=None):
    """Require the selected entry, leaf, and contract bindings."""
    return _verify(verdict, compiler, logic, checker, work, units, other, False)


def verify_inventory(verdict, compiler, logic, checker, work, *, units=None, other=None):
    """Require a full module replay, independent of the selected MIR call shape."""
    return _verify(verdict, compiler, logic, checker, work, units, other, True)


def _verify(verdict, compiler, logic, checker, work, units, other, inventory):
    """Run one fresh verdict under work and return a compact JSON-safe report."""
    verdict = Path(verdict).resolve(strict=True)
    compiler = Path(compiler).resolve(strict=True)
    logic = Path(logic).resolve(strict=True)
    retained = load(verdict.parent)
    if units is not None:
        need(retained == units, 'supplied proof units differ from retained inputs')
    units = retained
    expected = snapshot(verdict, units, checker, inventory)
    report = inputs(compiler, logic, units, expected)
    with tempfile.TemporaryDirectory(prefix='rattle-verdict-', dir=work) as folder:
        output = run(verdict, compiler, logic, Path(folder).resolve(), units)
        actual = snapshot(output, units, checker, inventory)
        compare(expected, actual)
        need(load(verdict.parent) == units, 'retained proof units changed during replay')
        need(inputs(compiler, logic, units, expected) == report, 'replay inputs changed')
        compare(expected, snapshot(verdict, units, checker, inventory))
        if other:
            negative(expected, actual, other, checker)
    report.update(
        mir_sha256=hashlib.sha256(actual.mir).hexdigest(),
        program_seal=actual.seals['Program'],
        program_sha256=hashlib.sha256(actual.modules['Program']).hexdigest(),
        module_count=len(actual.modules),
        inventory_sha256=digest_inventory({k: hashlib.sha256(v).hexdigest()
                                           for k, v in actual.modules.items()}),
    )
    tags = {name: read for name, (read, _) in actual.tags.items()}
    if inventory:
        report.update(mode='inventory', dependency_tags_sha256=digest_inventory(tags),
                      checked_body_tags=len(tags),
                      quoted_functions=sum(k.startswith('Quoted-') and '.function-' in k for k in tags),
                      contract_bodies=sorted(k for k in tags if k.endswith('-contract')))
    else:
        report.update(mode='entry', selected_tags=tags)
    return report


def publish(path, report):
    # A failed write must not leave a partial report or clobber an earlier one.
    with tempfile.NamedTemporaryFile('w', dir=path.parent) as tmp:
        json.dump(report, tmp, indent=2)
        tmp.write('\n')
        tmp.flush()
        os.link(tmp.name, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('verdict', type=Path)
    parser.add_argument('--compiler', required=True, type=Path)
    parser.add_argument('--logic', type=Path,
                        help='existing checked logic, otherwise use the sole validation-inputs file')
    parser.add_argument('--checker', default=os.environ.get('ANTT', 'antt'))
    parser.add_argument('--inventory', action='store_true',
                        help='replay all modules without requiring a supported direct entry')
    parser.add_argument('--report', type=Path, help='write the digest report to a new JSON file')
    parser.add_argument('--other', type=Path, help='another build with the same main for controls')
    args = parser.parse_args()
    if args.report:
        need(args.report.parent.is_dir() and not os.path.lexists(args.report),
             'report path must be new and inside an existing directory')
    verdict = args.verdict.resolve(strict=True)
    logic = args.logic
    if not logic:
        metadata = list(verdict.parent.glob('validation-inputs.*'))
        need(len(metadata) == 1, 'pass --logic for the retained checked logic directory')
        logic = Path(metadata[0].read_text().splitlines()[0])
    compiler = args.compiler.resolve(strict=True)
    check = verify_inventory if args.inventory else verify
    report = check(verdict, compiler, logic, args.checker, None, other=args.other)
    if args.report:
        publish(args.report, report)
    print('Confirmed', report['mode'], 'replay of', report['module_count'], 'generated modules')
    print('Program seal', report['program_seal'])


if __name__ == '__main__':
    main()
