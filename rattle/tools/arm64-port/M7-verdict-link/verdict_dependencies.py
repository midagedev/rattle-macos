# SPDX-License-Identifier: Apache-2.0
"""Join the retained checker's reads to concrete body/interface exports."""
import json
import re
import subprocess


def need(ok, why):
    if not ok:
        raise ValueError(why)


def read_modules(paths, checker):
    if not paths:
        return {}
    raw = subprocess.check_output([checker, 'print', '--json', '-j', '1', *paths])
    objects = {}
    for line in raw.splitlines():
        obj = json.loads(line)
        name = obj['module']
        need(obj['kind'] == 'module' and name not in objects and not
             (obj['axioms'] or obj['holes'] or obj['skipped_declarations']
              or obj['refused_declarations']), 'invalid dependency ' + name)
        objects[name] = obj
    need(len(paths) == len(objects) and all(p.stem in objects for p in paths),
         'unexpected dependency modules')
    return objects


def read_module(path, checker):
    return read_modules([path], checker)[path.stem]


def records(module, field, owner):
    result = {}
    for row in module[field]:
        if row['kind'] not in ('body', 'interface', 'scope'):
            continue
        if field == 'reads' and row.get('owner') != owner:
            continue
        key = row['kind'], row['name']
        need(key not in result and re.fullmatch('[0-9a-f]{64}', row['hash'] or ''),
             f'ambiguous {field} for {key}')
        result[key] = row['hash']
    return result


def connect(program, artifact):
    owner = artifact['module']
    need(program['kernel'] == artifact['kernel'], 'mismatched checker: ' + owner)
    reads = records(program, 'reads', owner)
    shows = records(artifact, 'shows', owner)
    for key, digest in reads.items():
        need(shows.get(key) == digest, 'stale ' + owner + ' ' + str(key))
    return {name: (digest, shows[kind, name]) for (kind, name), digest in reads.items()
            if kind == 'body'}


def evidence(cache, checker, infos, units, bindings):
    """Require checked definitions for every referenced quotation and selected contract."""
    program = infos['Program']
    owners = {r['owner'] for r in program['reads']
              if r['kind'] == 'body' and (r.get('owner') or '').startswith('Quoted-')}
    # Split quotation modules may place functions in a piece other than the code table.
    pieces = []
    for owner in sorted(owners - infos.keys()):
        need(re.fullmatch(r"Quoted-[A-Za-z0-9_-]+(?:\.piece'[0-9]+)?", owner),
             'invalid quotation module')
        pieces.append(cache / (owner + '.oantt'))
    infos.update(read_modules(pieces, checker))
    need(all(name in owners for name in infos if name.startswith('Quoted-')),
         'Program did not inspect a quoted code module')
    expected = {}
    for name, (module, index, label) in bindings.items():
        crate, function = label.decode().split('::')
        need(re.fullmatch('[A-Za-z0-9_-]+', crate), 'invalid contract crate')
        root, = {u.path.parent for u in units if u.path.stem == crate}
        contracts = 'Rattle-' + crate + '-contracts'
        path = root / (crate + '.contracts.cache') / (contracts + '.oantt')
        infos[contracts] = read_module(path, checker)
        expected[name + '-table'] = module + '.code'
        expected[name + '-function'] = module + '.function-' + str(index)
        expected[name + '-contract'] = contracts + '.' + function + '-contract'
        if name == 'entry':
            expected['guarantee'] = contracts + '.main-guarantee'
            expected['claim'] = contracts + '.main-claim'
            expected['ensures'] = contracts + '.main-ensures-as-written'
    matched = {}
    for owner, info in infos.items():
        if owner == 'Program':
            continue
        for full_name, values in connect(program, info).items():
            need(full_name.startswith(owner + '.') and full_name not in matched,
                 'ambiguous checked body ' + full_name)
            matched[full_name] = values
    need(set(expected.values()) <= matched.keys(),
         'unread quotation or contract ' + str(set(expected.values()) - matched.keys()))
    return {role: matched[key] for role, key in expected.items()}


def witness(pairs):
    # Numeric literals encode the entire fixed 32-byte digest. Equality is on
    # the recorded tags. The checker remains responsible for computing them.
    def values(column):
        return '[ ' + ', '.join(str(int(pair[column], 16)) for pair in pairs.values()) + ' ]'
    return f"""
abbrev pub read-tags : List ℕ
read-tags = {values(0)}

abbrev pub shown-tags : List ℕ
shown-tags = {values(1)}

pub same-bodies : read-tags ≡ shown-tags
same-bodies = refl
"""
