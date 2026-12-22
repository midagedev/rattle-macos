# SPDX-License-Identifier: Apache-2.0
"""Specialize the existing MIR shapes with stricter primitive acceptance checks."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile

from parse_all import HERE, declarations, positions, _proof


def strict(text):
    # Keep the same cursor movement and grammar. These are the writer choices
    # in compiler/mir/src/pack.rt, plus exact consumption of each raw list.
    for old, new in [
        ('255 || has_bytes 4 (Parser.byte.run input).1)',
         '255 || (has_bytes 4 (Parser.byte.run input).1 && leb 255 (parse Parser.u32 input)))'),
        ('bool = leaf Parser.byte (has_bytes 1)',
         'bool = leaf Parser.byte λ input. has_bytes 1 input && ltb (parse Parser.byte input) 2'),
        ('u128 = one_of [ [ u32 ], [ u64 ], [ u64, u64 ] ]',
         '''u128 =
    let at-least : ℕ → Shape = λ n. leaf Parser.u64 λ input. has_bytes 8 input && leb n (parse Parser.u64 input) in
    one_of [ [ u32 ], [ at-least (2 ^ 32) ], [ u64, at-least 1 ] ]'''),
        ('accepts_each _ zero _ = true', 'accepts_each _ zero input = eqb (length input) 0'),
    ]:
        if text.count(old) != 1:
            raise ValueError(f'upstream shape changed at {old}')
        text = text.replace(old, new)
    return text


def inputs(project, data):
    # Keep the validated environment intact. Portable staging writes absolute
    # mounts, so relocating this file within the work area changes no imports.
    runpy.run_path(str(HERE.parent / 'M7-mir-step/boundary.py'))['checked'](data)
    config = (project / 'antt-project.json').read_bytes()
    settings = json.loads(config)
    if settings['name'] != 'Validate' or not all(Path(path).is_absolute()
                                                 for path in settings['mounts'].values()):
        raise ValueError('expected portable Validate project with absolute mounts')
    pages = runpy.run_path(str(HERE.parent / 'M7-execution/coverage_pages.py'))['pages_source']
    portable = project / 'src'
    files = {'antt-project.json': config,
             'src/Directory.antt': (portable / 'Directory.antt').read_bytes(),
             'src/Pages.antt': (portable / 'Pages.antt').read_bytes()}
    if files['src/Pages.antt'] != pages(data).encode():
        raise ValueError('portable pages differ from the supplied MIR')
    lib = (portable / 'Lib.antt').read_text()
    groups, = re.findall(r'^groups = (\[[\d, ()\[\]\n]+\])$', lib, re.M)
    return files, groups


def stage(src, files, groups, data):
    for path, contents in files.items():
        (src.parent / path).write_bytes(contents)
    wire = runpy.run_path(str(HERE.parent / 'M7-execution/wire.py'))
    wire['stage_wire'](src)
    names = 'Format Utf8 Primitives Parser Shape Shapes Sound'.split()
    unfolding = []
    for name in names:
        file = src / f'{name}.antt'
        text = file.read_text().replace('MirStep.', 'Validate.')
        if name == 'Shape':
            text = strict(text)
        file.write_text(text)
        if name in ('Shape', 'Shapes'):
            unfolding.extend(name + '.' + x for x in re.findall(r'unfoldable pub (\w+) :', text))
    unfolding += ['Sound.is_sound']
    unfolding += ['Parser.' + x for x in 'return ◌>>=◌ take_bytes byte four_bytes u32 u64 counted_bytes raw'.split()]
    unfold = 'unfolding ' + ' '.join(unfolding)
    text = ''.join(f'pub mod {n}\n' for n in names + ['Pages', 'Directory'])
    text += (HERE / 'Canonical.antt').read_text().replace('GROUPS', groups).replace('UNFOLD', unfold)
    for kind, records in [('function', positions(data)), ('declaration', declarations(data))]:
        witnesses = []
        for p in records:
            text += f"""
pub strict-{p} : checked Shapes.{kind} (body {p}) ≡ true
{unfold}
strict-{p} = refl
"""
            witnesses.append(f'strict-{p}')
        text += f"""
pub strict-{kind} : (complete groups ≡ true) × Every Shapes.{kind} ({kind}-positions groups)
strict-{kind} = (verified-index, {_proof(witnesses)})
"""
    (src / 'Lib.antt').write_text(text)

def fingerprint(root):
    paths = [root / 'antt-project.json', *sorted((root / 'src').rglob('*'))]
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in paths if p.is_file()}


def admissions(src, output):
    counts = {}
    for path in sorted(src.glob('*.antt')):
        pattern = re.escape(str(path)) + r': ([1-9][0-9]*) declaration\(s\) admitted, 0 rejected, 0 with holes\b'
        results = re.findall('^' + pattern, output, re.M)
        if len(results) != 1:
            raise ValueError(f'missing clean proof result for {path.name}')
        counts[path.name] = int(results[0])
    return counts


def verify(project, data, work, checker):
    """Check precisely the supplied portable verdict, retaining checked sources."""
    project = Path(project)
    root = Path(work).resolve() / 'canonical'
    root.mkdir()
    src = root / 'src'
    src.mkdir()
    files, groups = inputs(project, data)
    stage(src, files, groups, data)
    before = fingerprint(root)
    cmd = [checker, 'check', '--no-cache', '-j', '1',
           '--step-limit', '10000000', src]
    result = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (root / 'check.log').write_text(result.stdout)
    if result.returncode:
        raise ValueError(f'canonical MIR check failed, see {root / "check.log"}\n{result.stdout[:500]}')
    counts = admissions(src, result.stdout)
    if fingerprint(root) != before or inputs(project, data) != (files, groups):
        raise ValueError('canonical proof inputs changed during validation')
    functions, declared = len(list(positions(data))), len(list(declarations(data)))
    # Six common definitions, sample + three controls and two aggregate proofs.
    if counts['Lib.antt'] != functions + declared + 12:
        raise ValueError('unexpected number of strict shape witnesses')
    report = dict(functions=functions, declarations=declared, records=functions + declared,
                  modules=len(counts), admitted=sum(counts.values()),
                  verdict_sha256=hashlib.sha256(data).hexdigest(),
                  source_sha256=hashlib.sha256(json.dumps(before, sort_keys=True).encode()).hexdigest())
    manifest = dict(report, files=before, per_module=counts)
    (root / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    parser.add_argument('verdict', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        report = verify(args.project, args.verdict.read_bytes(), work, os.environ.get('ANTT', 'antt'))
        print(f"Checked strict shapes of {report['records']} MIR records")


if __name__ == '__main__':
    main()
