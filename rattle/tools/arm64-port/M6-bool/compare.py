# SPDX-License-Identifier: Apache-2.0
"""Count exact before/after integer materializations in assembler objects."""
from collections import Counter
from pathlib import Path
import struct
import sys

import check


def counts(path):
    text = check.calls.section(path.read_bytes())
    words = [x for x, in struct.iter_unpack("<I", text)]
    triples = Counter(zip(words, words[1:], words[2:]))
    single = Counter(words)
    return {name: (triples[tuple(check.old(cc))], single[check.cset(cc, 6)])
            for name, _, cc in check.conditions}


def compare(previous, current):
    baseline = previous / "baseline.o"
    if baseline.read_bytes() != (current/"baseline.o").read_bytes():
        raise ValueError("ordinary baseline changed")
    before, after = (counts(work/"native.o") for work in (previous, current))
    converted = 0
    for name, (triples, direct) in before.items():
        remaining, now = after[name]
        if triples <= remaining or triples - remaining != now - direct:
            raise ValueError((name, before[name], after[name]))
        print(name, triples - remaining, "converted,", remaining, "remaining")
        converted += triples - remaining
    print(converted, "conversions across ten conditions, identical baseline object")


if __name__ == "__main__":
    compare(*(Path(arg) for arg in sys.argv[1:]))
