#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check quotations on a retained single or twice-call entry.mir."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from verdict_link import (HERE, HEADER, declarations, group_keys, load, match_verdict,
                          printed, quotation, read_program, require, selected)


def source(out):
    key, _, top = out['entry']
    leaf, _, body = out['leaf']
    twice = len(top) == 79
    offset = 32 if twice else 30
    target = int.from_bytes(top[offset:offset+8], 'little')
    require(target == leaf and key != target, 'unexpected call target')
    arg = int.from_bytes(top[offset+17:offset+25], 'little')
    const = int.from_bytes(body[-11:-3], 'little')
    require(arg < 256 and const < 256, 'expected u8 inputs')
    return HEADER + """from A64TwoCalls use caller as twice
from A64Dispatch.Call use caller
from A64Dispatch.Leaves use fn
from std.Bool use true, false
""" + declarations(out) + f"""
pub entry-match : quoted-entry ≡ {'twice' if twice else 'caller'} {leaf} {arg}
entry-match = refl

pub leaf-match : quoted-leaf ≡ fn {'true' if body[36] else 'false'} {const}
leaf-match = refl
"""


def check(root, text, checker, mutations):
    config = json.loads((HERE.parent / 'M7-two-calls/antt-project.json').read_text())
    config['mounts']['A64TwoCalls'] = '../M7-two-calls'
    config['name'] = 'VerdictLink'
    config['mounts'] = {k: str((HERE / v).resolve()) for k, v in config['mounts'].items()}
    (root / 'antt-project.json').write_text(json.dumps(config))
    path = root / 'src/Lib.antt'
    path.parent.mkdir()
    path.write_text(text)
    cmd = [checker, 'check', '--no-cache', '--no-advice', '-j', '1', path]
    subprocess.run(cmd, check=True)
    if mutations:
        for old, new, name in [('(function ', '(function 1', 'entry-match'),
                               ('(copy 0)', '(copy 9)', 'leaf-match')]:
            pos = text.index(old, text.index('quoted-' + name.split('-')[0] + ' ='))
            path.write_text(text[:pos] + new + text[pos+len(old):])
            bad = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            require(bad.returncode == 1 and f'in `{name}`' in bad.stdout, bad.stdout[:450])


def controls(verdict, checker):
    data = verdict.read_bytes()
    depth, key, items = read_program(data)
    crate = items[key][1].decode().split('::')[0]
    names, groups = group_keys(data, load(verdict.parent))
    cache = verdict.with_name(verdict.name + '.cache')
    text = printed(cache, 'Program', checker)
    limit = int.from_bytes(depth, 'little')
    main = int.from_bytes(key, 'little')
    refs = match_verdict(text, names, limit, main, crate)
    for bad in [(text, names, limit + 1, main, crate),
                (text, names, limit, main ^ 1, crate),
                (text, names[::-1], limit, main, crate),
                (text, names[:-1], limit, main, crate),
                (text, names, limit, main, crate + '-other'),
                (text.replace('x86_64', 'other'), names, limit, main, crate),
                (text.replace('linux_loader', 'stub'), names, limit, main, crate)]:
        try:
            match_verdict(*bad)
        except ValueError:
            continue
        raise AssertionError('accepted altered verdict')
    stem = 'Quoted-' + crate
    mod = refs[stem]
    source = printed(cache, mod, checker)
    try:
        quotation(source.replace('.function-0"', '.function-1"'), mod, groups[stem], main)
    except ValueError:
        return
    raise AssertionError('accepted wrong function binding')


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('verdict', type=Path)
    cli.add_argument('--mutations', action='store_true')
    args = cli.parse_args()
    checker = os.environ.get('ANTT', 'antt')
    out = selected(args.verdict, checker)
    if args.mutations:
        controls(args.verdict, checker)
    with tempfile.TemporaryDirectory() as work:
        check(Path(work), source(out), checker, args.mutations)


if __name__ == '__main__':
    main()
