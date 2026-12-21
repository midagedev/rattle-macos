# SPDX-License-Identifier: Apache-2.0
"""Validate every paired prologue against the same assembly workload before the pass."""
from collections import Counter
from pathlib import Path
import re
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent/'M7-writes'))
from measure import section

OLD = bytes.fromhex('e60300aa a6831ef8 e60301aa a6031ef8')
NEW = bytes.fromhex('a1033ea9 e60301aa 1f2003d5 1f2003d5')
HEAD = bytes.fromhex('fd7bbfa9 fd030091')


def read(obj):
    text = bytes(section(obj.read_bytes()))
    symbols = subprocess.check_output(['nm', '-n', obj], text=True)
    rows = re.findall(r'^([0-9a-fA-F]+) [Tt] (.+)$', symbols, re.M)
    return text, [(int(a, 16), n) for a, n in rows]


def find(text, symbols, names):
    overflow, = [a for a, name in symbols if name == '_overflow']
    hits = {}
    for name in names:
        # Some names also identify metadata records in __text.
        entry, = [a for a, n in symbols if n == name and text.startswith(HEAD, a)]
        first, = struct.unpack_from('<I', text, entry+8)
        size = (first >> 10) & 4095
        if first & 0xffc003ff == 0xd10003a6:
            guard = entry+12
        elif first & 0xffc003ff == 0xd14003a6:
            second, = struct.unpack_from('<I', text, entry+12)
            if not size or second & 0xffc003ff != 0xd10000c6:
                raise ValueError(f'invalid second adjustment at {name}')
            size = (size << 12) + ((second >> 10) & 4095)
            guard = entry+16
        else:
            raise ValueError(f'no stack adjustment at {name}')
        cmp, cond, jump, sp = struct.unpack_from('<4I', text, guard)
        delta = ((jump & 0x3ffffff) ^ 0x2000000) - 0x2000000
        if (size < 32 or size % 16 or cmp != 0xeb1b00df or cond != 0x5400004a
                or sp != 0x910000df or jump >> 26 != 5 or guard+8+delta*4 != overflow):
            raise ValueError(f'invalid frame or overflow target at {name}')
        site = guard+16
        if not text.startswith(NEW, site) or site in hits:
            raise ValueError(f'expected unique paired spill at {name}')
        hits[site] = (entry, name)
    if not hits or text.count(NEW) != len(hits):
        raise ValueError('missing or unreported paired spill')
    return hits


def verify(root):
    names = re.findall(r'^native-local pair (.+)$', (root/'native.log').read_text(), re.M)
    text, symbols = read(root/'native.o')
    old, previous = read(root/'old.o')
    if len(old) != len(text) or symbols != previous:
        raise ValueError('different text length or symbol layout')
    hits = find(text, symbols, names)
    for site, (entry, name) in hits.items():
        if old[entry:site] != text[entry:site] or not old.startswith(OLD, site):
            raise ValueError(f'unexpected control prefix or spill at {name}')
    first = min(hits)
    entry = hits[first][0]
    for offset in (entry, entry+8, first-8, first, first+4, first+8, first+12):
        damaged = bytearray(text)
        damaged[offset] ^= 1
        try:
            find(damaged, symbols, names)
        except ValueError:
            continue
        raise ValueError(f'accepted changed entry at {offset}')
    print(f'{len(hits)} paired entries checked against the control, seven mutations rejected')
    print(dict(Counter(name.split("::")[0] for name in names)))


if __name__ == '__main__':
    verify(Path(sys.argv[1]))
