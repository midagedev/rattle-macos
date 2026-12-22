# SPDX-License-Identifier: Apache-2.0
"""Audit generated dependencies without assuming a particular entry body."""
from verdict_link import group_keys, item_id, match_verdict, printed, read_program
from verdict_dependencies import connect, need, read_modules


def audit(verdict, units, checker, modules):
    data = verdict.read_bytes()
    limits, main, items = read_program(data)
    crate = units[0].path.stem
    label = (crate + '::main').encode()
    need(main == item_id(label) and items[main][:2] == ('function', label),
         'wrong main in inventory')
    names, keys = group_keys(data, units)
    text = printed(verdict.with_name(verdict.name + '.cache'), 'Program',
                   checker, infos=modules)
    refs = match_verdict(text, names, int.from_bytes(limits, 'little'),
                         int.from_bytes(main, 'little'), crate)
    program = modules['Program']
    owners = {r['owner'] for r in program['reads']
              if r['kind'] in ('body', 'interface', 'scope') and r.get('owner')}
    need({n for n in owners if n.startswith('Quoted-')} <= modules.keys(),
         'missing generated quotation')
    # Only unsliced contract caches are read separately. The sliced std proof
    # inputs and checked logic are pinned in full by replay_verdict.inputs.
    contracts = {}
    for path in dict.fromkeys(u.path for u in units if u.path.suffix == '.typing'):
        base = 'Rattle-' + path.stem + '-contracts'
        for owner in owners:
            if owner == base or owner.startswith((base + '-', base + '.')):
                need('/' not in owner and '\\' not in owner, 'invalid module path')
                contracts[owner] = path.parent / (path.stem + '.contracts.cache') / (owner + '.oantt')
    external = read_modules(sorted(contracts.values()), checker)
    need(not modules.keys() & external.keys(), 'ambiguous generated module')
    tags = {}
    for owner, obj in {**modules, **external}.items():
        if owner in owners:
            for full, values in connect(program, obj).items():
                need(full.startswith(owner + '.') and full not in tags, 'ambiguous dependency')
                tags[full] = values
    need('Rattle-' + crate + '-contracts.main-guarantee' in tags, 'missing main guarantee')
    checked = set()
    for name, ref in refs.items():
        need(ref + '.code' in tags, 'unread quoted code table ' + ref)
        expected = set(range(len(keys[name])))
        ids = [int(tag.rsplit('-', 1)[1]) for tag in tags
               if tag.split('.')[0] == name and '.function-' in tag]
        need(len(ids) == len(expected) and set(ids) == expected,
             'quoted function coverage mismatch in ' + name)
        checked.update(keys[name])
    need(len(checked) == sum(1 for v in items.values() if v[0] == 'function'),
         'uncovered MIR function')
    return tags
