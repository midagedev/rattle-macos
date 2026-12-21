# SPDX-License-Identifier: Apache-2.0
"""A conservative X17 dataflow check for the old linked stride fixture."""
from collections import Counter
from graphlib import TopologicalSorter
import struct


def relative(w):
    """PC-relative direct transfers in words, including calls."""
    if w & 0x7c000000 == 0x14000000:
        return ((w & 0x3ffffff) ^ 0x2000000) - 0x2000000
    if w & 0xff000000 == 0x54000000 or w & 0x7e000000 == 0x34000000:
        return (((w >> 5) & 0x7ffff) ^ 0x40000) - 0x40000
    if w & 0x7e000000 == 0x36000000:
        return (((w >> 5) & 0x3fff) ^ 0x2000) - 0x2000
    return None


def effect(w):
    """Return kill, pass, or None for reads and unknown instructions."""
    rd, rn, rm = w & 31, (w >> 5) & 31, (w >> 16) & 31
    if w & 0xff800000 in (0xd2800000, 0x92800000):  # MOVZ, MOVN (never MOVK)
        return 'kill' if rd == 17 else 'pass'
    if w & 0xffe00c00 == 0xf8400000 and rn != 17:  # LDUR X, no writeback
        return 'kill' if rd == 17 else 'pass'
    if w in (0xd503201f, 0x1a9f17e6):  # NOP, CSET W6,EQ
        return 'pass'
    if w & 0x9f000000 == 0x90000000 and rd != 17:  # ADRP
        return 'pass'
    if 17 in (rd, rn):
        return None
    # ADD/SUB immediate (with or without flags), unsigned-offset scalar
    # LDR/STR and unscaled LDUR/STUR, Q-register pair with offset.
    if (w & 0x9f800000 == 0x91000000 or w & 0x3f800000 == 0x39000000
            or w & 0x3fa00c00 == 0x38000000 or w & 0xff800000 == 0xad000000):
        return 'pass'
    # ADDS/SUBS or ORR, X registers without a shift.
    if rm != 17 and w & 0xffe0fc00 in (0xab000000, 0xeb000000, 0xaa000000):
        return 'pass'
    return None


def walk(code, sites):
    inner = {i+j for i in sites for j in (1, 2)}
    for i, w in enumerate(code):
        delta = relative(w)
        if delta is not None and i+delta in inner:
            raise ValueError(f'direct jump into stride at {i*4:#x}')
    # Model every other candidate as already folded. Its MOVZ cannot
    # discharge this obligation. Explore both successors of every B.cond.
    stack = [(i+3, False) for i in sites]
    seen = set()
    stats = Counter()
    graph = {}
    while stack:
        i, callee = stack.pop()
        if (i, callee) in seen:
            continue
        seen.add((i, callee))
        if not 0 <= i < len(code) or i in inner:
            raise ValueError(f'bad stride successor {i*4:#x}')
        w = code[i]
        targets = []
        if i in sites:
            targets = [i+3]
        elif w >> 26 == 37 and not callee:
            # Check all callee paths AND the continuation, even if the
            # callee overwrites X17. No assumption of a call clobber.
            stack.append((i+relative(w), True))
            targets = [i+1]
            stats['calls'] += 1
        elif w == 0xd65f03c0 and callee:
            stats['callee returns'] += 1
        elif w >> 26 == 5:
            targets = [i+relative(w)]
        elif w & 0xff000010 == 0x54000000:
            targets = [i+relative(w), i+1]
            stats['conditional'] += 1
        elif effect(w) == 'kill':
            stats['full writes'] += 1
        elif effect(w) == 'pass':
            targets = [i+1]
        else:
            raise ValueError(f'possible X17 read or unknown at {i*4:#x}: {w:08x}')
        stack.extend((t, callee) for t in targets)
        if not callee:
            graph[i] = targets
    # Outside callees, require a finite path to a full overwrite. Loops
    # inside a callee must be safe even when they never return.
    TopologicalSorter(graph).prepare()
    stats['reachable'] = len(seen)
    return dict(stats)


def audit(text, rows):
    valid = {row[:3] for row in rows}
    code = [w for w, in struct.iter_unpack('<I', text)]
    sites = set()
    for i, w in enumerate(code):
        if w == rows[0][0] and code[i+1:i+2] == [rows[0][1]]:
            if tuple(code[i:i+3]) not in valid:
                raise ValueError(f'uncovered continuation at {i*4:#x}')
            sites.add(i)
    if not sites:
        raise ValueError('expected pre-optimization stride sites')
    print('Sites by ADDS word', dict(Counter(hex(code[i+2]) for i in sites)))
    print('X17 flow', walk(code, sites))


def negatives(row):
    read = 0xaa1103e6
    kill = 0xd2800011
    ret = 0xd65f03c0
    for tail in [
        [read], [0xf2800011], [0xf8400231], [0x54000040, kill, read],
        [0x97ffffff, kill], [0x94000002, kill, read, ret],
        [0x94000002, read, ret], [*row, read], [0x14000000], [ret],
    ]:
        try:
            walk([*row, *tail], {0, 3} if len(tail) == 4 and tail[0] == row[0] else {0})
        except ValueError:
            continue
        raise ValueError(('accepted unsafe scratch fixture', tail))
    print('Rejected ten X17 path mutations')
