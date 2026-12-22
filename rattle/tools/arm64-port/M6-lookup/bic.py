# SPDX-License-Identifier: Apache-2.0
"""Compare experimental BIC selection with baseline and an O3 build before M6-tidy."""
import argparse
from pathlib import Path
import random
import tempfile

from native import build, here


def run(work, old, current):
    rng = random.Random(48)
    fixture = (here/"source.rt").read_text()
    original, = [line for line in fixture.splitlines() if line.startswith("pub fn changed(")]
    leaves, calls, targets = [], [], {}
    for width in (32, 64):
        mask = (1 << width) - 1
        values = (0, 1, mask // 3, mask // 5, mask - 1, mask)
        pairs = [(x, y) for x in values for y in values]
        pairs.extend((rng.getrandbits(width), rng.getrandbits(width)) for _ in range(28))
        for prefix, expr, oracle in [
            ("changed", "x & (x ^ y)", lambda x, y: x & ~y),
            ("reverse", "y & (x ^ y)", lambda x, y: y & ~x),
            ("union", "x | (x ^ y)", lambda x, y: x | y),
        ]:
            name = prefix + ("32" if width == 32 else "")
            targets[name] = width, prefix
            leaf = original.replace("pub fn changed", "fn " + name).replace("u64", f"u{width}")
            leaves.append("#[inline(never)]\n" + leaf.replace("x & (x ^ y)", expr))
            for x, y in pairs:
                calls.append(f"if {name}({x}, {y}) != {oracle(x,y)} {{ return {len(targets)}; }}")
    src = work/"bic.rt"
    src.write_text("\n".join(leaves + ["fn main() -> u8 {"] + calls + ["42", "}"]))
    build(work, current, "baseline", src, targets)
    before = build(work, old, "control", src, targets)
    after = build(work, current, "native", src, targets)
    for name, (width, prefix) in targets.items():
        a, b = before[name], after[name]
        # eor 2, 0, 1 and then and 0, 1, 2 or orr 0, 0, 2.
        body = {"changed": [0x0a210000], "reverse": [0x4a010002, 0x0a020020],
                "union": [0x4a010002, 0x2a020000]}[prefix]
        tail = [w | (width == 64) << 31 for w in body] + [0x14000001, 0xaa0003e6, 0x910003bf, 0xa8c17bfd, 0xd65f03c0]
        if a[:7] != b[:7] or b[7:] != tail or len(a) <= len(b):
            raise ValueError((name, list(map(hex, a)), list(map(hex, b))))
        print(name, len(a), "->", len(b), "words")
    print(len(calls), "calls per mode, two BIC leaves and four other controls")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("current", type=Path)
    parser.add_argument("--work", type=Path)
    args = parser.parse_args()
    if args.work:
        args.work.mkdir()
        run(args.work, args.old, args.current)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            run(Path(tmp), args.old, args.current)
