# SPDX-License-Identifier: Apache-2.0
"""Check Branch26 relocation from retained Rattle objects through signed ARM64 fetch."""
import argparse
import os
import runpy
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent


def numbers(data):
    return '[ ' + ', '.join(map(str, data)) + ' ]' if data else '[]'


def pages(data):
    return ('from Prim.Native.Nat use ℕ\nfrom std.List use List, [], ◌∷◌\n'
            'abbrev pub pages : List (List ℕ)\npages = [\n' +
            ',\n'.join('    '+numbers(data[i:i+1024]) for i in range(0, len(data), 1024)) + '\n]\n')


def proposal(proof, top, child):
    manifest = runpy.run_path(str(HERE.parent/'M7-replay/retained.py'))
    crates, _ = manifest['objects'](Path(proof))
    pair = 'second' in top
    twice = bool(top.get('twice'))
    if pair and twice:
        raise ValueError('two calls require the unary leaf')
    args = dict(TWICE=str(twice).lower(), TRAP_PC=child['trap'], TRAP_ROW=child['trap_row'],
                CALL_INDEX=8+pair, CALL_OFFSET=32+4*pair)
    objects = {}
    for prefix, item, count, reloc in [('CALLER', top, 15+pair+4*twice, 22+14*twice), ('LEAF', child, top['leaf_words'], 8)]:
        name = item['name'].encode()
        parts = name.split(b'::')
        crate = parts[0].decode()
        if crate not in crates:
            raise ValueError(f'{crate} missing from object manifest')
        if len(name) >= 255:
            raise ValueError('long names require a different definition shape')
        data = (crates[crate]/(crate+'.rto')).read_bytes()
        label = bytes([len(name)]) + name
        candidates = []
        i = 0
        while (i := data.find(label, i)) != -1:
            if i >= 9 and data[i-9] == 0:
                end = i + len(label)
                size = int.from_bytes(data[end:end+4], 'little')
                code = end + size + 9
                if data[code-5:code] == struct.pack('<BI', 0, count*4+4):
                    candidates.append((i-9, data[end+4:end+4+size], code))
            i += 1
        if len(candidates) != 1:
            raise ValueError(f'expected one short Function code record for {name!r}')
        start, interface, code = candidates[0]
        end = code+count*4+4+reloc
        words = struct.unpack_from(f'<{count}I', data, code)
        for key, val in dict(PC=item['pc'], ROW=item['row'], POS=item['pos'], START=start,
                             SIZE=end-start, N=count, INTERFACE=numbers(interface),
                             WORDS=numbers(words), PATH=numbers([numbers(p) for p in parts])).items():
            args[prefix+'_'+key] = val
        objects[prefix] = (data, code, end)
    src = (HERE/'ObjectCall.antt').read_text()
    for name, val in args.items():
        src = src.replace(name, str(val))
    return objects, src, args


def render(proof, top, child):
    objects, src, _ = proposal(proof, top, child)
    return {'ObjectA': pages(objects['CALLER'][0]), 'ObjectB': pages(objects['LEAF'][0]),
            'ObjectCall': src}


def directory(data, record, child):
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
        raise ValueError('only short import counts supported')
    imports = [numbers([count])]
    pos = index + 1
    matches = 0
    for _ in range(count):
        tag, item, n = little(pos, 1), little(pos+1, 8), little(pos+9, 1)
        if tag not in (0, 5) or n == 255:
            raise ValueError('outside the Function/Recipe import profile')
        pos += 10
        name = data[pos:pos+n]
        pos += n
        size = little(pos)
        interface = data[pos+4:pos+4+size]
        pos += size+4
        if tag == 0 and name == child['name'].encode():
            imports.append('declaration 0 LEAF_POS LEAF_PATH LEAF_INTERFACE')
            matches += 1
        else:
            imports.append(f'other {tag} {item} {numbers(name)} {numbers(interface)}')
    if matches != (1 if count else 0):
        raise ValueError('missing or repeated direct callee import')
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
    for i, size in enumerate(sizes):
        if start <= record < start+size:
            return ' ++\n        '.join(imports), numbers(sizes[:i]), numbers(sizes[i+1:]), numbers(sizes)
        start += size
    raise ValueError('candidate outside the indexed blocks')


def render_indexed(proof, top, child):
    objects, src, args = proposal(proof, top, child)
    for key in ('CALLER', 'LEAF'):
        imports, before, after, sizes = directory(objects[key][0], args[key+'_START'], child)
        if (key == 'LEAF') != (imports == '[ 0 ]'):
            raise ValueError('expected caller imports and independent leaf')
        args[key+'_IMPORTS'] = imports
        args[key+'_BEFORE'] = before
        args[key+'_AFTER'] = after
        args[key+'_SIZES'] = sizes
    index = (HERE/'ObjectIndex.antt').read_text()
    for name, val in reversed(args.items()):
        index = index.replace(name, str(val))
    return {'ObjectA': pages(objects['CALLER'][0]), 'ObjectB': pages(objects['LEAF'][0]),
            'ObjectCall': src, 'ObjectIndex': index}


def render_checked(proof, top, child):
    return {**render_indexed(proof, top, child), 'ObjectChecks': (HERE/'ObjectChecks.antt').read_text()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exe', type=Path)
    parser.add_argument('--work', type=Path)
    parser.add_argument('--mutations', action='store_true')
    a = parser.parse_args()
    sys.path.insert(0, str(HERE.parent/'M7-validate'))
    from check import inputs, stage
    exe = a.exe.resolve()
    proof = exe.with_name(exe.name+'.build')/'prove'
    data, binary, groups, selected, top = inputs(exe, [], None, True)
    with TemporaryDirectory(suffix='.noindex') as temp:
        root = a.work.resolve() if a.work else Path(temp)
        root.mkdir(exist_ok=True)
        src = stage(root, data, binary, groups, selected, top)
        child = next(s for s in selected if s['name'] == top['callee'])
        for name, module in render_checked(proof, top, child).items():
            (src/(name+'.antt')).write_text(module)
        (src/'Lib.antt').write_text(''.join(f'pub mod {p.stem}\n' for p in sorted(src.glob('*.antt')) if p.stem!='Lib'))
        cmd = [os.environ['ANTT'], 'check', '-j', '1', '--no-advice', 'src/ObjectChecks.antt']
        subprocess.run(cmd + ['--no-cache'], cwd=root, check=True)
        if a.mutations:
            objects, _, args = proposal(proof, top, child)
            caller, code, end = objects['CALLER']
            leaf, target, tail = objects['LEAF']
            footer = len(caller)-24-int.from_bytes(caller[-12:-8], 'little')-12
            directory_start = footer-int.from_bytes(caller[footer:footer+4], 'little')
            imported = caller.index(child['name'].encode(), directory_start, footer)
            mutations = [
                ('call target', 'A', caller, end - 8),
                ('field', 'A', caller, end - 10),
                ('call site', 'A', caller, end - 14),
                ('BL opcode', 'A', caller, code + 35 + 4*('second' in top)),
                ('overflow target', 'B', leaf, tail - 1),
                ('leaf body', 'B', leaf, target),
            ]
            if top.get('twice'):
                mutations += [('first target', 'A', caller, end-22),
                              ('second BL opcode', 'A', caller, code+51)]
            index_mutations = [
                ('imported interface', 'A', caller, imported+len(child['name'].encode())+4),
                ('index length', 'A', caller, footer),
                ('block checksum', 'A', caller, footer-9),
                ('recipe count', 'A', caller, 51+int.from_bytes(caller[31:39], 'little')),
                ('thunk record', 'B', leaf, args['LEAF_START']-1),
                ('descriptors record', 'B', leaf, tail),
            ]
            extra = [
                ('checksum of index', 'A', caller, footer-1),
                ('checksum of listing size', 'B', leaf, len(leaf)-1),
            ]
            def reject(path, changed, label, goal):
                original = path.read_text()
                try:
                    path.write_text(changed)
                    out = subprocess.run(cmd, cwd=root, text=True, capture_output=True)
                    if out.returncode != 1 or f'in `{goal}`' not in out.stdout + out.stderr:
                        raise RuntimeError(f'unexpected {label} result: {out.stdout} {out.stderr}')
                    print('Rejected', label, flush=True)
                finally:
                    path.write_text(original)

            for goal, cases in [('objects', mutations), ('indexed', index_mutations), ('checks', extra)]:
                for label, module, raw, index in cases:
                    bad = bytearray(raw)
                    bad[index] ^= 1
                    reject(src/f'Object{module}.antt', pages(bad), label, goal)
            call = src/'ObjectCall.antt'
            reject(call, call.read_text().replace('dest - site', 'dest - (site + 4)'),
                   'displacement relative to next instruction', 'resolved')
        print('Resolved', top['name'], 'to', child['name'], flush=True)


if __name__ == '__main__':
    main()
