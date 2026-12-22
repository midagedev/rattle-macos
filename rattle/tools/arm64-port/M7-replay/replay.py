# SPDX-License-Identifier: Apache-2.0
"""Generate a portable join from the verifier directory to retained proof units."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'M7-grammar'))
from retained import load
from boundary import Reader, read_program
from source_records import blocks, listing, proposals, source
sys.path.pop(0)


def stage(src, proof_dir, verdict, groups, *, units=None):
    """Write two Validate modules and return their names in dependency order."""
    layers = load(proof_dir) if units is None else units
    _, _, items = read_program(verdict)
    keys = {int.from_bytes(key, 'little') for key in items}
    packed = source(keys).split('abbrev pub unit-ok :')[0]
    # The fixed M7-grammar example accepts only one-byte labels.
    start = packed.index('abbrev pub short-size :')
    end = packed.index('-- The byte count', start)
    packed = packed[:start] + (HERE / 'RecordSize.antt').read_text() + '\n' + packed[end:]
    packed = packed.replace('short-size b pos', 'record-size b pos')
    scan = (HERE / 'ReplayScan.antt').read_text().replace('PACKED_SOURCE', packed.rstrip())
    (src / 'ReplayScan.antt').write_text(scan)

    names, parts = [], []
    proof = 'refl'
    for i, unit in enumerate(layers):
        cur = Reader(unit.data)
        functions = proposals(cur, keys)
        middle = cur.pos
        declarations = proposals(cur, keys)
        cur.finish()
        names.append(f'unit-{i}')
        parts.append(f"""-- {unit.path.name}, offset {unit.offset}
abbrev pub unit-{i} : Layer
unit-{i} = ({blocks(unit.data)}, {cur.pos}, {middle}, {functions}, {declarations})

pub checked-{i} : layer directory {i} unit-{i} ≡ true
checked-{i} = refl""")
    for i in reversed(range(len(layers))):
        proof = f'both checked-{i} ({proof})'
    text = (HERE / 'Replay.antt').read_text().replace('DIRECTORY', groups)
    text = text.replace('LAYERS', '\n\n'.join(parts)).replace('INPUTS', listing(names))
    (src / 'Replay.antt').write_text(text.replace('MATCH_PROOF', proof))
    return ['ReplayScan', 'Replay']
