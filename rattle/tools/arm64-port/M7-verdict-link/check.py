#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check quotations on a retained single or twice-call entry.mir."""
import argparse
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

from verdict_link import (HERE, HEADER, PAIR_HEADER, declarations, group_keys, load, match_verdict,
                          printed, quotation, read_program, require, selected, render, literal, parse, witness)
from verdict_dependencies import read_module, connect


def source(out):
    key, _, top = out['entry']
    leaf, _, body = out['leaf']
    twice = len(top) == 79
    offset = 32 if twice else 30
    target = int.from_bytes(top[offset:offset+8], 'little')
    require(target == leaf and key != target, 'unexpected call target')
    arg = int.from_bytes(top[offset+17:offset+25], 'little')
    if len(top) == 69:
        second = int.from_bytes(top[58:66], 'little')
        require(second < 256, 'expected second byte')
        caller = f'pair {leaf} {arg} {second}'
        if len(body) == 49:
            fn = f'arithmetic u8 {str(bool(body[38])).lower()}'
        elif len(body) == 48:
            tag = {10: 0, 11: 2, 12: 1}[body[38]]
            fn = f'logical u8 {tag}'
        else:
            require(len(body) == 72 and body[39] in (23, 25), 'invalid selection')
            fn = f'choose u8 {str(body[39] == 25).lower()}'
    else:
        const = int.from_bytes(body[-11:-3], 'little')
        require(const < 256, 'expected constant byte')
        caller = f"{'twice' if twice else 'caller'} {leaf} {arg}"
        fn = f'fn {str(bool(body[36])).lower()} {const}'
    require(arg < 256, 'expected argument byte')
    return HEADER + PAIR_HEADER + """from A64TwoCalls use caller as twice
from A64Dispatch.Call use caller
from A64Dispatch.CallPair use caller as pair
from A64Dispatch.Leaves use fn
from A64Dispatch.Binary use fn as arithmetic
from A64Dispatch.Logical use fn as logical
from A64Dispatch.Select use fn as choose
from std.Bool use true, false
""" + declarations(out) + f"""
pub entry-match : quoted-entry ≡ {caller}
entry-match = refl

pub leaf-match : quoted-leaf ≡ {fn}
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
                               ('(copy 0)', '(copy 9)', 'leaf-match'),
                               ('shown-tags = [ ', 'shown-tags = [ 1, ', 'same-bodies')]:
            start = 0 if name == 'same-bodies' else text.index('quoted-' + name.split('-')[0] + ' =')
            pos = text.index(old, start)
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


def logical_siblings(verdict, checker):
    """Check AND/OR in the XOR fixture even though its entry calls only XOR."""
    data = verdict.read_bytes()
    _, _, items = read_program(data)
    _, groups = group_keys(data, load(verdict.parent))
    mod = 'Quoted-logical'
    text = printed(verdict.with_name(verdict.name + '.cache'), mod, checker)
    proofs = ''
    for name, opcode, tag in [('and8', 10, 0), ('or8', 11, 2)]:
        key, = [k for k, row in items.items() if row[1] == ('logical::' + name).encode()]
        require(items[key][2][38] == opcode, 'unexpected logical opcode')
        term = quotation(text, mod, groups[mod], int.from_bytes(key, 'little'))
        proofs += f"""
abbrev pub quoted-{name} : Function
quoted-{name} = {literal(parse(term))}

pub match-{name} : quoted-{name} ≡ logical u8 {tag}
match-{name} = refl
"""
    return proofs


def stale(verdict, checker, other=None):
    data = verdict.read_bytes()
    _, main, rows = read_program(data)
    crate = rows[main][1].decode().split('::')[0]
    cache = verdict.with_name(verdict.name + '.cache')
    program = read_module(cache / 'Program.oantt', checker)
    quote = read_module(cache / ('Quoted-' + crate + '.oantt'), checker)
    connect(program, quote)
    # Mutate only the recorded data used for the join. No files are edited.
    for mode in ('body', 'interface', 'scope'):
        rows = [dict(r) for r in quote['shows']]
        hit, = [r for r in rows if r['kind'] == mode and r.get('name') == quote['module'] + '.code']
        hit['hash'] = f"{int(hit['hash'], 16)^1:064x}"
        try:
            connect(program, dict(quote, shows=rows))
        except ValueError as error:
            if not str(error).startswith('stale '):
                raise
            continue
        raise AssertionError('accepted stale ' + mode)
    if other:
        wrong = read_module(other.with_name(other.name + '.cache') / 'Program.oantt', checker)
        require(wrong['kernel'] == program['kernel'], 'stale test needs same kernel')
        try:
            connect(wrong, quote)
        except ValueError as error:
            if str(error).startswith('stale '):
                return
            raise
        raise AssertionError('accepted cross-build quotation')


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('verdict', type=Path)
    cli.add_argument('--mutations', action='store_true')
    cli.add_argument('--logical-siblings', action='store_true',
                     help='also check retained logical::and8 and logical::or8 terms')
    cli.add_argument('--other', type=Path,
                     help='reject another build with the same entry name and a different body')
    cli.add_argument('--stage', type=Path, metavar='EXE',
                     help='exercise the native render API with a real portable report')
    args = cli.parse_args()
    checker = os.environ.get('ANTT', 'antt')
    if args.stage:
        validate = HERE.parent / 'M7-validate'
        sys.path.insert(0, str(validate))
        api = runpy.run_path(str(validate / 'check.py'))
        with tempfile.TemporaryDirectory() as tmp:
            parts = api['inputs'](args.stage, [], args.verdict.parent, True)
            api['stage'](Path(tmp), *parts)
            report = dict(functions=parts[-2], entry=parts[-1])
            require('pub quoted-outcome :' in render(args.verdict, report, checker),
                    'missing certificate')
    tags = {}
    out = selected(args.verdict, checker, tags=tags)
    if args.mutations:
        controls(args.verdict, checker)
    if args.mutations or args.other:
        stale(args.verdict, checker, args.other)
    text = 'from Prim.Native.Nat use ℕ\nfrom std.List use List\n' + source(out) + witness(tags)
    if args.logical_siblings:
        text += logical_siblings(args.verdict, checker)
    with tempfile.TemporaryDirectory() as work:
        check(Path(work), text, checker, args.mutations)


if __name__ == '__main__':
    main()
