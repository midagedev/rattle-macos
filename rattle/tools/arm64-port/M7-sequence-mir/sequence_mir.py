# SPDX-License-Identifier: Apache-2.0
"""Propose and check literal-call test sequences from retained verdict MIR."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PORT = HERE.parent
sys.path.insert(0, str(PORT / 'M7-mir-step'))
from boundary import Reader, checked, read_program, item_id
sys.path.pop(0)


def need(test, msg):
    if not test:
        raise ValueError(msg)


def offsets(data):
    r = Reader(checked(data))
    r.take(12)
    out = {}
    for _ in range(r.count()):
        for kind in ['function', 'declaration']:
            for _ in range(r.count()):
                pos = r.pos
                key = r.take(8)
                r.take(r.count())
                n = r.number(4)
                if kind == 'function':
                    out[key] = pos, r.pos
                r.take(n)
    return out


PAIR = bytes.fromhex('0a02940000000a038e0000000a057c0000000a053c000000')
TAIL = bytes.fromhex('050502060200040505')


def manifest(data):
    _, key, items = read_program(data)
    positions = offsets(data)
    kind, label, payload = items[key]
    need(kind == 'function' and label.endswith(b'::main') and item_id(label) == key, 'main')
    r = Reader(payload)

    def expect(*xs):
        at = r.pos
        need(r.take(len(xs)) == bytes(xs), f'bad sequence at +{at}: {xs}')

    expect(0, 0, 0, 6, 0)
    count = r.number(1)
    variables = r.take(r.number(4))
    expect(0)
    statements = r.number(1)
    length = r.number(4)
    need(length == len(payload) - r.pos, 'statement length')
    locals_ = bytearray([6, 0])
    calls = []
    paired = 0

    def call(dst, flag, mode):
        start = r.pos
        expect(4, dst, 0)
        target = r.take(8)
        need(target in positions and target != key, 'invalid function reference')
        name = items[target][1]
        need(item_id(name) == target, 'bad function name')
        expect(0)
        n = r.number(1) - 1
        need(n in (1, 2), 'arity')
        expect(11*n, 0, 0, 0)
        args = []
        for j in range(n):
            expect(1, 6)
            if not j:
                lane = r.number(1)
                need(lane in range(4), 'argument type')
            else:
                expect(lane)
            args.append(r.number(8))
        expect(0, flag, 2, 22)
        boolean = payload[r.pos] == 1
        ty = [1] if boolean else [6, lane]
        expect(*ty, 0, dst, 1, *ty)
        expected = r.number(8)
        bits = 8 << lane
        need(max(args) < 1 << bits and expected < (2 if boolean else 1 << bits), 'operand width')
        expect(8, 0, flag)
        if mode == 1:
            expect(0, 2, 2, 0, 0, 0, 12, 0, 12, 1)
        elif mode == 2:
            expect(0, 2, 2, 0, 0, 0, 12, 1)
        else:
            expect(2, 12, 0, 0, 0)
        row = dict(name=name.decode(), args=args, expected=expected, id=int.from_bytes(target, 'little'),
                   pos=positions[target][0], bits=bits, boolean=boolean, offset=start)
        calls.append(row)
        return ty

    while len(payload) - r.pos > 17:
        base = 1 + 2 * len(calls)
        pair = payload[r.pos] == 10
        if pair:
            expect(*PAIR)
            left = call(base + 2, base, 1)
            right = call(base + 3, base + 1, 2)
            locals_.extend([1, 1, *left, *right])
            paired += 1
        else:
            left = call(base + 1, base, 0)
            locals_.extend([1, *left])
        expect(13, 1, 6, 0)
        error = r.number(8)
        need(error < 256, 'error byte')
        calls[-1]['error'] = error
        if pair:
            calls[-2]['error'] = error
        else:
            expect(0)
    expect(0, 0, 0, 1, 6, 0)
    success = r.number(8)
    expect(13, 0, 0)
    r.finish()
    need(calls and success < 256 and count == 2 * len(calls) + 10, 'locals count')
    need(variables == locals_ + TAIL, 'locals layout')
    need(statements == 3 * len(calls) - 5 * paired + 3, 'statement count')
    return dict(calls=calls, success=success)


def ns(xs):
    return '[ ' + ', '.join(map(str, xs)) + ' ]'


def path(name):
    return ns(ns(x.encode()) for x in name.split('::'))


def render(data, report, proposal):
    rows = manifest(data)
    calls = rows['calls']
    need(len(proposal['calls']) == len(calls) and proposal['success'] == rows['success'],
         'wrong entry length or success status')
    functions = {s['name']: s for s in report['functions']}
    source = (HERE / 'SequenceMir.antt').read_text()
    for i, (row, proposed) in enumerate(zip(calls, proposal['calls'])):
        need(all(row[k] == proposed[k] for k in ['name', 'args', 'expected', 'error']),
             f'wrong call at {i}')
        item = functions[row['name']]
        need(row['pos'] == item['pos'] and row['bits'] == item['bits']
             and row['boolean'] == ('compare' in item) and type(item['pc']) is int,
             f'wrong function metadata for {row["name"]}')
        lane = (8, 16, 32, 64).index(row['bits'])
        source += f"""
abbrev pub test-{i} : Test
test-{i} = record {{
    pos = {row['pos']}; id = {row['id']}; pc = {item['pc']};
    name = {path(row['name'])}; lane = {lane}; boolean = {str(row['boolean']).lower()};
    args = {ns(row['args'])}; expected = {row['expected']}; error = {row['error']}
}}
"""
    source += f"""
abbrev pub tests : List Test
tests = {ns('test-' + str(i) for i in range(len(calls)))}

abbrev pub success : ℕ
success = {rows['success']}
"""
    good = '(λ ctx loc. (refl, refl, refl, refl, λ a b. refl),\n    '
    slots = good * len(calls) + 'tt' + ')' * len(calls)
    return {
        'SequenceMir': source,
        'SequenceProof': proof(data, calls),
        'SequenceEnter': (HERE / 'SequenceEnter.antt').read_text(),
        'SequencePath': (HERE / 'SequencePath.antt').read_text(),
        'SequenceClaim': (HERE / 'SequenceClaim.antt').read_text(),
        'SequenceTree': (HERE / 'SequenceTree.antt').read_text(),
        'SequenceRun': (HERE / 'SequenceRun.antt').read_text().replace('SLOT_PROOFS', slots),
    }


def proof(data, calls):
    _, key, items = read_program(data)
    entry, payload = offsets(data)[key]
    raw = items[key][2]
    clauses = []
    i = 0
    while i < len(calls):
        where = calls[i]['offset']
        if raw[where-24:where] == PAIR:
            clauses.append(f'either test-{i} test-{i+1}')
            i += 2
        else:
            clauses.append(f'single test-{i}')
            i += 1
    r = Reader(checked(data))
    r.take(12)
    units = []
    for _ in range(r.count()):
        streams = []
        for _ in range(2):
            start = r.pos
            positions = []
            for _ in range(r.count()):
                positions.append(r.pos)
                r.take(8)
                r.take(r.count())
                r.take(r.number(4))
            streams.append(f'({start}, {r.pos}, {ns(positions) if positions else "[]"})')
        units.append('(' + ', '.join(streams) + ')')
    witness = f"""
abbrev pub entry-name : List (List ℕ)
entry-name = {path(items[key][1].decode())}

abbrev pub entry-pos : ℕ
entry-pos = {entry}

abbrev pub entry-start : ℕ
entry-start = {payload}

abbrev pub clauses : List Group
clauses = {ns(clauses)}

abbrev pub index : Groups
index = {ns(units)}
"""
    tests = ', '.join('test-' + str(i) for i in range(len(calls)))
    bound = '((refl, refl, refl, refl),\n    ' * len(calls) + 'tt' + ')' * len(calls)
    return ((HERE / 'SequenceProof.antt').read_text().replace('TEST_NAMES', tests)
            .replace('OFFSETS', ns(payload + x['offset'] for x in calls)).replace('WITNESS', witness).replace('BOUND_CALLS', bound))


def native():
    return {'VSequenceDecoded': (HERE / 'SequenceDecoded.antt').read_text()}


def join_source():
    """Native final theorem, once VLoad and the concrete leaf evidence are present."""
    return (HERE / 'SequenceJoin.antt').read_text()
