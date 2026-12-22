# SPDX-License-Identifier: Apache-2.0
"""Specialize the existing MIR shapes with stricter primitive acceptance checks."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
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


def stage(src, project, data):
    sys.path[:0] = [str(HERE.parent / name) for name in ('M7-replay', 'M7-validate')]
    from check_replay import stage_directory, directory, pages_source
    from wire import stage_wire
    groups, indexed = directory(data)
    stage_directory(project, src)
    (src / 'Pages.antt').write_text(pages_source(data))
    stage_wire(src)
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
    return len(indexed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    parser.add_argument('verdict', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        src = Path(work) / 'src'
        src.mkdir()
        count = stage(src, args.project, args.verdict.read_bytes())
        subprocess.run([os.environ.get('ANTT', 'antt'), 'check', '--no-cache', '-j', '1',
                        '--step-limit', '10000000', 'src/Lib.antt'], cwd=work, check=True)
        print(f'Checked strict shapes of {count} MIR records')


if __name__ == '__main__':
    main()
