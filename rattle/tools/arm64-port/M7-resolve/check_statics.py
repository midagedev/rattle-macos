#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check static declarations with the upstream MIR contract compiler."""
import argparse
from pathlib import Path
import subprocess

from check_lookup import directory, project
from native import denotation, imports
from native_statics import render


def reject(work, command):
    path = work / 'VStatics.antt'
    original = path.read_text()
    old = 'scalar_constant'
    pos = original.index(old, original.index('expected = '))
    zero = original.index(' 0)', pos)
    try:
        path.write_text(original[:zero] + ' 1)' + original[zero+3:])
        p = subprocess.run(command, cwd=work, text=True, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT)
        if p.returncode <= 0 or 'VStatics.antt:' not in p.stdout or 'decoded ' not in p.stdout:
            raise ValueError('expected rejection of changed constant\n' + p.stdout[:1600])
        print('Rejected changed nested scalar constant')
    finally:
        path.write_text(original)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('compiler', 'work', 'logic', 'std', 'mir'):
        parser.add_argument('--' + name, type=lambda p: Path(p).resolve(), required=True)
    parser.add_argument('--mutation', action='store_true')
    a = parser.parse_args()
    a.work.mkdir()
    a.artifacts = None
    data = a.mir.read_bytes()
    root = a.work / 'directory'
    root.mkdir()
    src, _, _ = project(root, data)
    modules = {'V' + name: imports((src / (name + '.antt')).read_text())
               for name in ('Pages', 'Directory')}
    modules['VStatics'] = render(data, directory)
    modules['VLookup'] = imports((src / 'Lookup.antt').read_text())
    for name in ('Load', 'LinkOrder', 'Platform', 'Bundle'):
        file = 'LinkOrder' if name == 'LinkOrder' else 'Native' + name
        modules['V' + name] = Path(__file__).with_name(file + '.antt').read_text()

    def stage(_, work, lib, args):
        text = lib.read_text()
        for name, contents in modules.items():
            path = work / (name + '.antt')
            path.write_text(contents)
            args.extend(['--antt', f'{path.name}={path}'])
            text += f'pub mod {name}\n'
        (work / 'Lib.antt').write_text(text)

    denotation.grammar.run_contracts(a, stage, reject)
    for module in modules:
        output = a.work / 'mir.contracts.cache' / f'Rattle-mir-specs.{module}.oantt'
        if not output.stat().st_size:
            raise ValueError(module)
    print('Checked', ', '.join(modules))


if __name__ == '__main__':
    main()
