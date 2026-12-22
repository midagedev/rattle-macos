# SPDX-License-Identifier: Apache-2.0
"""Regenerate the complete, ordered baseline Function prefix from retained RTOs."""
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import struct
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
PORT = HERE.parent
call = runpy.run_path(str(PORT/'M7-rto-call/check.py'))
numbers = call['numbers']


def model():
    def excerpt(source, first, stop):
        s = (PORT/source).read_text()
        return s[s.index(first):s.index(stop, s.index(first))]
    obj = 'M7-rto-call/ObjectCall.antt'
    idx = 'M7-rto-call/ObjectIndex.antt'
    common = '\n'.join([
        excerpt(obj, 'abbrev pub window :', '-- For the one-call'),
        excerpt(obj, 'abbrev pub fix :', 'abbrev pub patch :'),
        excerpt(idx, 'abbrev pub pages-ok :', 'abbrev pub Boundary :'),
        excerpt(idx, 'abbrev pub other :', 'abbrev pub caller-sizes :'),
        excerpt('M7-rto-layout/ObjectLayout.antt', 'abbrev pub room :', 'pub rounded :'),
        excerpt('M7-startup/Startup.antt', 'abbrev pub commands :', 'abbrev pub Data :'),
    ])
    return (HERE/'ManyModel.antt').read_text().replace('COMMON', common)


class Unsupported(ValueError):
    """A known structural limitation, only reported before staging."""


def index_of(data):
    """Propose block lengths and import declarations, to be re-encoded in AnTT."""
    def little(pos, size=4):
        if not 0 <= pos <= len(data)-size:
            raise ValueError('RTO field out of bounds')
        return int.from_bytes(data[pos:pos+size], 'little')

    start = 51 + little(31, 8)
    end = len(data)-24-little(len(data)-12)
    index = end-12-little(end-12)
    count = little(index, 1)
    if count == 255:
        raise Unsupported('only short import counts supported')
    imports = [numbers([count])]
    pos = index + 1
    for _ in range(count):
        tag, item, n = little(pos, 1), little(pos+1, 8), little(pos+9, 1)
        if tag not in (0, 5) or n == 255:
            raise Unsupported('outside the Function/Recipe import profile')
        pos += 10
        name = data[pos:pos+n]
        pos += n
        size = little(pos)
        interface = data[pos+4:pos+4+size]
        pos += size+4
        imports.append(f'other {tag} {item} {numbers(name)} {numbers(interface)}')
    size = little(pos)
    if size % 8 or pos+4+size > end-20:
        raise ValueError('unexpected length table')
    sizes = [little(pos+4+i, 8) for i in range(0, size, 8)]
    # Fail early on oversized proposed lengths. The indexed theorem
    # independently checks the same bounds against the original pages.
    if any(n < 8 for n in sizes) or start+sum(sizes) != index:
        raise ValueError('block lengths do not partition the definitions')
    if little(pos+4+size) != size or pos+8+size*2 != end-20:
        raise ValueError('unexpected checksum table')
    return ' ++\n        '.join(imports), sizes, start


def nested(entries):
    return ''.join('('+s+',\n    ' for s in entries)+'refl'+')'*len(entries)


def text_bounds(binary):
    end, commands = runpy.run_path(str(PORT/'M7-rto-layout/check.py'))['commands'](binary)
    starts = [p for cmd, p, n in commands if cmd == 0x80000028 and n == 24]
    if len(starts) != 1 or sum(cmd == 0x80000028 for cmd, _, _ in commands) != 1:
        raise ValueError('missing or ambiguous LC_MAIN')
    off, = struct.unpack_from('<Q', binary, starts[0]+8)
    first = (end+16383)//16384*16384
    if off < first or off >= len(binary) or off % 16:
        raise ValueError('invalid LC_MAIN offset')
    return 0x100000000+first, 0x100000000+off


def _prepare(proof, data, binary, groups, emit):
    cursor, stop = text_bounds(binary)
    api = runpy.run_path(str(PORT/"M7-validate/check.py"))
    sym = api["symbols"](binary)
    trap, trap_row = sym['_overflow']
    entry, main_row = sym['_main']
    if entry != stop:
        raise ValueError('LC_MAIN disagrees with _main')
    _, main, items = api["read_program"](data)
    offsets = api["directory"](data)[1]
    crates, _ = runpy.run_path(str(PORT/'M7-replay/retained.py'))['objects'](proof)
    ids = {v[1]: k for k, v in items.items() if v[0] == 'function'}
    if any(name[:-6].encode() not in ids for name, (pc, _) in sym.items()
           if name.endswith('.thunk') and pc < entry):
        raise Unsupported('text includes non-verdict thunks')
    rows = [(ids[name[:-6].encode()], pc, row) for name, (pc, row) in
            sorted(sym.items(), key=lambda s: s[1][0]) if name.endswith('.thunk') and pc < entry]
    if not rows or rows[-1][0] != main:
        raise Unsupported('expected final main Function before LC_MAIN')
    positions = {k: i for i, (k, _, _) in enumerate(rows)}
    owners = {items[k][1].split(b'::')[0].decode() for k in positions}
    files = {}
    modules = {'ManyModel': model()} if emit else {}
    imports, defs = [], []
    for crate, folder in crates.items():
        if crate not in owners:
            continue
        f = len(files)
        raw = (folder/(crate+'.rto')).read_bytes()
        declarations, sizes, start = index_of(raw)
        files[crate] = f, raw, sizes, start
        if not emit:
            continue
        modules[f'ManyObject{f}'] = call['pages'](raw)
        imports.append(f'from Validate.ManyObject{f} use pages as pages{f}')
        defs.append(f"""abbrev pub file{f} : Object
file{f} = record {{ owner = {numbers(crate.encode())}; pages = pages{f}; lengths = {numbers(sizes)};
    imports = {declarations} }}""")
    if set(files) != owners:
        raise Unsupported('some thunks have no matching crate in objects.tsv')
    for i, (key, pc, row) in enumerate(rows):
        name = items[key][1]
        path = name.split(b'::')
        f, raw, sizes, start = files[path[0].decode()]
        if len(name) >= 255:
            raise Unsupported('long Function name')
        marker = b'\x00'+key+bytes([len(name)])+name
        rec = raw.find(marker, start, start+sum(sizes))
        if rec < 0:
            raise ValueError(f'missing Function record for {name!r}')
        block = next(j for j in range(len(sizes)) if rec < start+sum(sizes[:j+1]))
        p = rec + 10 + len(name)
        end = p+4+struct.unpack_from('<I', raw, p)[0]
        interface = raw[p+4:end]
        size = struct.unpack_from('<I', raw, end+1)[0]
        block_pos = start+sum(sizes[:block])
        limit = block_pos+sizes[block]
        if end+5+size > limit:
            raise ValueError('Function code crosses block boundary')
        if raw[block_pos:block_pos+2] != bytes([4, 5]) or raw[end] != 0:
            raise Unsupported('requires four definitions starting with Recipe and plain Code')
        if size % 4 or size > len(raw):
            raise ValueError('invalid code length')
        words = struct.unpack_from(f'<{size//4-1}I', raw, end+5)
        q = end+5+size
        if q >= limit:
            raise ValueError('missing relocation count')
        if size < 28 or raw[q] in (0, 255) or raw[q+1:q+8] != bytes([20, 0, 0, 0, 8, 3, 1]):
            raise Unsupported('requires short relocations and a stack check at +20')
        if pc < cursor+16:
            raise ValueError('overlapping text batches')
        if pc > cursor+16:
            raise Unsupported('additional text between Function batches')
        cursor = pc + (size+15)//16*16
        refs = []
        for j in range(raw[q]-1):
            r = q+8+14*j
            if r+6 > limit:
                raise ValueError('truncated relocation')
            if raw[r+4:r+6] != bytes([8, 0]):
                raise Unsupported('only direct Branch26 Function calls after stack check')
            if r+14 > limit:
                raise ValueError('truncated direct relocation')
            off, target = struct.unpack_from('<I2x8s', raw, r)
            if target not in positions:
                raise Unsupported('call leaves the selected text prefix')
            refs.append(f'({off//4}, {positions[target]})')
        after = q+8+14*len(refs)
        width = end-rec
        if rec != block_pos+1+2*width+50+6 or after+width+60 != limit:
            raise Unsupported('noncanonical Recipe, Thunk or Descriptors size')
        if not emit:
            continue
        defs.append(f"""abbrev pub batch{i} : Batch
batch{i} = record {{ object = {f}; block = {block}; at = {offsets[key][2]};
    path = {numbers(map(numbers, path))}; interface = {numbers(interface)};
    pc = {pc}; row = {row}; raw = {numbers(words)}; refs = {numbers(refs)} }}""")
    if cursor > entry:
        raise ValueError('truncated text prefix')
    if cursor < entry:
        raise Unsupported('additional text before LC_MAIN')
    if not emit:
        return [items[k][1].decode() for k, _, _ in rows], len(files)
    params = dict(IMPORTS='\n'.join(imports), DEFINITIONS='\n\n'.join(defs),
                  GROUPS=groups, TRAP=trap, TROW=trap_row, MROW=main_row,
                  FILES=numbers([f'file{i}' for i in range(len(files))]),
                  ROWS=numbers([f'batch{i}' for i in range(len(rows))]),
                  INDEXED=nested(['(refl, refl, refl, refl, refl, refl)']*len(files)),
                  EVIDENCE=nested(['(refl, refl, refl, refl, omega, omega, refl, refl, refl)']*len(rows)))
    text = (HERE/'ManyLayout.antt').read_text()
    for k, value in params.items():
        text = text.replace(k, str(value))
    modules['ManyLayout'] = text
    return modules


def inspect_profile(proof, data, binary, groups):
    """Only absence of structural support may skip staging, never proof failure."""
    try:
        names, count = _prepare(proof, data, binary, groups, False)
        return None, names, count
    except Unsupported as exc:
        return str(exc), [], 0


def limitation(proof, data, binary, groups):
    return inspect_profile(proof, data, binary, groups)[0]


def render(proof, data, binary, groups):
    return _prepare(proof, data, binary, groups, True)


def word_count(item):
    """Full Function length, including RET, excluding the RTO trailing zero."""
    full = item['bits'] == 64
    if item['literal'] is not None:
        return 16 if full else 17
    if 'select' in item:
        return 31 if full else 33
    if 'compare' in item:
        return 22 if full else 24
    return (19 if full else 21) + int(bool(item.get('logical')))


def render_selected(names, functions):
    """Bind individual leaf report rows to ManyLayout in report order."""
    indices = {name: i for i, name in enumerate(names)}
    if len(indices) != len(names) or not functions:
        raise ValueError('expected distinct layout names and at least one leaf')
    batches, claims, projections, proofs = [], [], [], []
    for j, fn in enumerate(functions):
        name = fn['name']
        if name not in indices or indices[name] == len(names)-1:
            raise ValueError('not a selected leaf: '+name)
        i = indices.pop(name)
        batch = f'batch{i}'
        batches.append(batch)
        path = numbers([numbers(part.encode()) for part in name.split('::')])
        fields = (fn['pos'], fn['payload'], fn['pc'], fn['row'], word_count(fn), fn['trap'])
        if not all(type(n) is int and n >= 0 for n in fields):
            raise ValueError('invalid report coordinates')
        claim = f"Bound {i} {batch} {path} {' '.join(map(str, fields))} z"
        claims.append(claim)
        slot = '.1'*i+'.0'
        projections.append(f"""pub selected-{j} : (z : ℕ) → z % 4 ≡ 0 → vm + vm-size + z ≤ 2 ^ 64 →
    {claim}
selected-{j} z align fit =
    (refl, refl, refl, refl, refl, refl, refl, refl,
     evidence{slot}, evidence{slot}.7, (loaded z align fit).1{slot})""")
        proofs.append(f'selected-{j} z align fit')
    return ((HERE/'ManySelected.antt').read_text()
            .replace('BATCHES', ', '.join(batches))
            .replace('PROJECTIONS', '\n\n'.join(projections))
            .replace('CLAIMS', ' ×\n    '.join(claims))
            .replace('PROOFS', ',\n    '.join(proofs)))


def run(exe, work, mutations, report=None, all_leaves=False):
    api = runpy.run_path(str(PORT/"M7-validate/check.py"))
    proof = exe.with_name(exe.name+'.build')/'prove'
    names = [name[:-6] for name in api["symbols"](exe.read_bytes())
             if name.endswith('.thunk') and not name.endswith('::main.thunk')]
    data, binary, groups, selected, _ = api["inputs"](exe, names[:1])
    src = api["stage"](work, data, binary, groups, selected)
    modules = render(proof, data, binary, groups)
    if report or all_leaves:
        reason, names, _ = inspect_profile(proof, data, binary, groups)
        if reason:
            raise ValueError(reason)
        functions = (json.loads(report.read_text())['functions'] if report
                     else api["inputs"](exe, names[:-1])[3])
        modules['ManySelected'] = render_selected(names, functions)
    modules['FetchSlide'] = (PORT/'M7-validate-leaf/FetchSlide.antt').read_text()
    for name, text in modules.items():
        (src/(name+'.antt')).write_text(text)
    (src/'Lib.antt').write_text(''.join(f'pub mod {p.stem}\n' for p in sorted(src.glob('*.antt')) if p.stem != 'Lib'))
    cmd = [os.getenv('ANTT', 'antt'), 'check', '-j', '1', '--no-advice', 'src/ManyLayout.antt']
    goal = 'src/ManySelected.antt' if 'ManySelected' in modules else cmd[-1]
    subprocess.run(cmd[:-1] + [goal, '--no-cache'], cwd=work, check=True)
    if not mutations:
        return
    text = modules['ManyLayout']
    path = src/'ManyLayout.antt'
    def bump(pattern):
        return re.sub(pattern, lambda m: m[1]+str(int(m[2])+1), text, count=1)
    cases = [
        ('block index', bump(r'(block = )(\d+)'), 'evidence'),
        ('relocation target', bump(r'(refs = \[ \(\d+, )(\d+)'), 'evidence'),
        ('object index', bump(r'(lengths = \[ )(\d+)'), 'indexed'),
        ('alignment', text.replace('(text + 16)', '(text + 32)'), 'layout-ok'),
        ('LC_MAIN length', text.replace('≡ 24)', '≡ 32)'), 'layout-ok'),
    ]
    reject(work, cmd, path, text, cases)
    if 'ManySelected' in modules:
        selected_controls(work, names, functions)


def selected_controls(work, names, functions):
    cmd = [os.getenv('ANTT', 'antt'), 'check', '-j', '1', '--no-advice', 'src/ManySelected.antt']
    path = work/cmd[-1]
    text = path.read_text()
    cases = []
    for key in ('pos', 'payload', 'pc', 'row'):
        bad = dict(functions[0])
        bad[key] += 1
        cases.append((key, render_selected(names, [bad, *functions[1:]]), 'selected-0'))
    bad = dict(functions[0])
    bad['bits'] = 8 if bad['bits'] == 64 else 64
    cases.append(('word count', render_selected(names, [bad, *functions[1:]]), 'selected-0'))
    reject(work, cmd, path, text, cases)


def reject(work, cmd, path, text, cases):
    try:
        for label, mutant, goal in cases:
            if text == mutant:
                raise ValueError('missing mutation site: '+label)
            path.write_text(mutant)
            out = subprocess.run(cmd, cwd=work, text=True, capture_output=True)
            if out.returncode != 1 or f'in `{goal}`' not in out.stdout + out.stderr:
                raise ValueError(f'{label}: unexpected result: '+(out.stdout+out.stderr)[:400])
            print('rejected:', label)
    finally:
        path.write_text(text)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exe', type=Path)
    parser.add_argument('--work', type=Path)
    parser.add_argument('--mutations', action='store_true')
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument('--report', type=Path)
    scope.add_argument('--all-leaves', action='store_true')
    args = parser.parse_args()
    with TemporaryDirectory(suffix='.noindex') as tmp:
        run(args.exe.resolve(), args.work or Path(tmp), args.mutations, args.report, args.all_leaves)
