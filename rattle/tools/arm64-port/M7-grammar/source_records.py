# SPDX-License-Identifier: Apache-2.0
"""Produce independent file bytes and untrusted cursor proposals for native AnTT."""
from pathlib import Path

from boundary import Reader

HERE = Path(__file__).resolve().parent
CRATES = ('access', 'alloc', 'std', 'heap', 'os', 'core')


def listing(xs):
    contents = ', '.join(map(str, xs))
    return '[ ' + contents + ' ]' if contents else '[]'


def blocks(data):
    """256-byte leaves with 16 children at each internal level."""
    row = [f'0x{int.from_bytes(data[i:i+256], "little"):x}' for i in range(0, len(data), 256)]
    for _ in range(3):
        row = ['[\n    ' + ',\n    '.join(row[i:i+16]) + '\n    ]' for i in range(0, len(row), 16)]
    return listing(row)


def lookup(keys):
    if not keys:
        return 'false'
    if len(keys) == 1:
        return f'eqb x {keys[0]}'
    mid = len(keys) // 2
    return f'cond (ltb x {keys[mid]}) ({lookup(keys[:mid])}) ({lookup(keys[mid:])})'


def proposals(reader, keys):
    groups = []
    for index in range(reader.count()):
        start = reader.pos
        key = reader.number(8)
        reader.take(reader.count())
        reader.take(reader.number(4))
        if index % 16 == 0:
            groups.append([0, [], 0])
        groups[-1][0] = reader.pos
        groups[-1][1].append(reader.pos - start)
        groups[-1][2] += int(key in keys)
    return listing(f'({end}, {listing(sizes)}, {count})' for end, sizes, count in groups)


def source(keys):
    tree = 'abbrev pub wanted : ℕ → Bool\nwanted x = ' + lookup(sorted(keys))
    return (HERE / 'Source.antt').read_text().replace('LOOKUP', tree)


def contents(data, keys):
    reader = Reader(data)
    reader.take(58)
    functions = proposals(reader, keys)
    middle = reader.pos
    declarations = proposals(reader, keys)
    return f"""
abbrev pub raw-source : Blocks
raw-source = {blocks(data)}

abbrev pub raw-size : ℕ
raw-size = {len(data)}

abbrev pub functions : List Batch
functions = {functions}

abbrev pub declarations : List Batch
declarations = {declarations}

abbrev pub checked-unit : Bool
checked-unit = equal-bytes 1 raw-source 0 (take 58 app-file) && unit-ok raw-source raw-size {middle} functions declarations fn-bytes decl-bytes

pub checked : checked-unit ≡ true
checked = refl
"""


def modules():
    return ['Source', *('Raw' + c.capitalize() for c in CRATES), 'FileIntegrity', 'Integrity', 'Certified']


def read_proofs(crate, module, size):
    """Split the proof term only. AnTT computes the required number of batches."""
    args = f'{module}.raw-source {module}.raw-size'
    words = 4 * ((size - 66) // 32 + 1)
    proof = f'{crate}-header'
    declarations = [f'pub {proof} : headers {args} ≡ true\n{proof} = refl']
    for i in range((words + 16383) // 16384):
        name = f'{crate}-batch-{i}'
        declarations.append(f'pub {name} : batch {args} {i} ≡ true\n{name} = refl')
        proof = f'both ({proof}) {name}'
    test = f'reads-ok {args}'
    declarations.append(f'pub {crate}-reads : {test} ≡ true\n{crate}-reads = {proof}')
    return test, '\n\n'.join(declarations)


def stage(path, work):
    from boundary import read_verdict
    _, items = read_verdict((path / 'p.build/prove/p.mir').read_bytes())
    keys = {int.from_bytes(k, 'little') for k in items}
    (work / 'Source.antt').write_text(source(keys))
    imports = []
    checks = []
    proof = 'conjunction (conjunction all-wanted integrity-ok) reads-proof'
    read_proof = 'page-proof'
    reads, batches = [], []
    raw_imports = []
    raw_checks = []
    for crate in CRATES:
        module = 'Raw' + crate.capitalize()
        data = (path / (crate + '.mir')).read_bytes()
        header = """from Prim.Native.Nat use ℕ
from std.Bool use Bool, true, ◌&&◌
from std.Path use ◌≡◌, refl
from std.List use List, [], ◌∷◌
from native.List use take
from Rattle.mir.specs.Source use Blocks, Batch, unit-ok, equal-bytes
from Rattle.mir.specs.Verdict use app-file
"""
        if crate in ('heap', 'os', 'core'):
            header += (f'from Rattle.mir.specs.Replay use {crate}-functions as fn-bytes, '
                       f'{crate}-declarations as decl-bytes\n')
        else:
            header += """abbrev pub fn-bytes : List (List ℕ)
fn-bytes = []

abbrev pub decl-bytes : List (List ℕ)
decl-bytes = []
"""
        text = contents(data, keys)
        (work / (module + '.antt')).write_text(header + text)
        test, declarations = read_proofs(crate, module, len(data))
        reads.append(test)
        batches.append(declarations)
        read_proof = f'both ({read_proof}) {crate}-reads'
        raw_imports.append(f'use Rattle.mir.specs.{module}')
        raw_checks.append(f'raw-ok {module}.raw-source {module}.raw-size')
        imports.append(f'from Rattle.mir.specs.{module} use checked-unit as {crate}-ok, checked as {crate}-checked')
        checks.append(crate + '-ok')
        proof = f'conjunction ({proof}) {crate}-checked'
    (work / 'FileIntegrity.antt').write_bytes((HERE / 'FileIntegrity.antt').read_bytes())
    integrity = (HERE / 'Integrity.antt').read_text()
    integrity = integrity.replace('RAW_IMPORTS', '\n'.join(raw_imports))
    integrity = integrity.replace('BATCHES', '\n\n'.join(batches))
    integrity = integrity.replace('READS', ' &&\n    '.join(reads)).replace('READ_PROOF', read_proof)
    (work / 'Integrity.antt').write_text(integrity.replace('RAW_CHECKS', ' &&\n    '.join(raw_checks)))
    template = (HERE / 'Certified.antt').read_text()
    text = template.replace('IMPORTS', '\n'.join(imports)).replace('CHECKS', ' && '.join(checks))
    (work / 'Certified.antt').write_text(text.replace('CERTIFICATE', proof))


def negative_cases(work):
    """Corrupt a retained body, an unselected ID and coverage of the lookup."""
    import re
    from boundary import item_id

    main = item_id(b'app::main')
    identifier = int.from_bytes(main, 'little')
    lookup = work / 'Source.antt'
    old, = [line for line in lookup.read_text().splitlines() if line.startswith('wanted x = ')]
    body = old[len('wanted x = '):]
    yield lookup, old, f'wanted x = cond (eqb x {identifier}) false ({body})', ('all-wanted =', 'Certified.antt:')
    # Change only the stored checksum. Record contents and framing stay intact.
    access = work / 'RawAccess.antt'
    last, = re.findall(r'^ +(0x[0-9a-f]+),?$', access.read_text(), re.M)
    size = int(re.search(r'^raw-size = (\d+)$', access.read_text(), re.M)[1])
    changed = f'0x{int(last, 16) ^ (1 << (8 * (size - 1))):x}'
    yield access, last, changed, ('integrity-ok =', 'Integrity.antt:')
    pages = work / 'Pages.antt'
    trailer = re.search(r'(\d+)(\s*\]\s*\]\s*)\Z', pages.read_text())
    yield pages, trailer[0], str(int(trailer[1]) ^ 1) + trailer[2], ('integrity-ok =', 'Integrity.antt:')
    for module in ('RawAlloc', 'RawHeap'):
        path = work / (module + '.antt')
        # Positions refer to the independently packed fixture. Both first
        # streams start with a five-byte count. The second heap function
        # starts at 250, putting its ID across the first block boundary.
        blocks_in = re.findall(r'^ +(0x[0-9a-f]+),?$', path.read_text(), re.M)
        old = blocks_in[0 if module == 'RawAlloc' else 1]
        data = bytearray(int(old, 16).to_bytes(256, 'little'))
        if module == 'RawAlloc':
            data[63:71] = main
        else:
            data[250 + 8 + 1 + data[2] + 4 - 256] ^= 1
        new = f'0x{int.from_bytes(data, "little"):x}'
        yield path, old, new, ('checked =',)
