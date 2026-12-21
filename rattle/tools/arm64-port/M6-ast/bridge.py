# SPDX-License-Identifier: Apache-2.0
"""Cross-check one shared ARM64 encoder expression against typed packed MIR."""
from pathlib import Path
import re
import sys
from measure import bodies

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "M6-reuse"))
from check import regions
from mir import functions

U32 = ("Ty", "Int", ("IntTy", "U32"))
U64 = ("Ty", "Int", ("IntTy", "U64"))
I32 = ("Ty", "Int", ("IntTy", "I32"))


def literal(ty, bits):
    return ("Operand", "Constant", ty, ("u64", bits))


def lower(rows):
    # Restricted to the two known single-parameter signatures below.
    if len(rows) != 9 or [r[0] for r in rows] != [36, 0, 0, 38, 36, 0, 0, 0, 0]:
        return None
    if [r[3] for r in rows] != [3, 0, 0, 2, 3, 0, 0, 0, 0]:
        return None
    if [rows[i][2] for i in (2, 5, 6, 8)] != [b"|", b"value", b">>", b"u32"]:
        return None
    if any(rows[i][1] != 2 for i in (1, 7)):
        return None
    high, shift = (int(rows[i][2], 0) for i in (1, 7))
    if not (0 <= high < 2**32 and 0 <= shift < 64):
        return None
    right = ("Binary", U64, ("BinaryOp", "Shr", ("Mode", "Strict")), U64,
             ("Input", 0, U64), literal(I32, shift))
    return ("Binary", U32, ("BinaryOp", "BitOr"), U32, literal(U32, high),
            ("Cast", U32, U64, U32, right))


def main(probe, packed):
    path = here.parents[2] / "compiler/backend/arm64/encode/src/imm.rt"
    source = path.read_bytes()
    owners = {m.end()-1: m[1].decode() for m in re.finditer(
        rb"pub fn (arith|split_arith)\(value: u64\) -> Option<\w+> \{", source)}
    if set(owners.values()) != {"arith", "split_arith"} or len(owners) != 2:
        raise ValueError("unexpected source signatures")
    targets = {"arm64_encode::imm::"+n for n in owners.values()}
    actual = {n: (k, t) for k, n, _, t in functions(packed) if n in targets}
    matched = []
    for start, rows, spans in bodies(probe, [path], locations=True):
        if start not in owners:
            continue
        name = "arm64_encode::imm::"+owners[start]
        key, fn = actual[name]
        if fn[3][1:] != (U64,):
            raise ValueError("wrong parameter")
        candidates = [tree for tree, size, call in regions(fn) if size == 3 and not call]
        hits = [(i, tree) for i in range(len(rows)) if (tree := lower(rows[i:i+9])) is not None]
        if len(hits) != 1 or candidates.count(hits[0][1]) != 1:
            raise ValueError((name, "ambiguous or absent match"))
        i, tree = hits[0]
        lo, hi = spans[i]
        print(name, key.hex(), path.name, source.count(b"\n", 0, lo)+1, source[lo:hi].decode())
        for j, replacement in [(1, b"0x1001"), (2, b"&"), (5, b"other"),
                               (6, b"<<"), (7, b"13"), (8, b"u64")]:
            changed = rows[i:i+9]
            form, token, _, count = changed[j]
            changed[j] = form, token, replacement, count
            if lower(changed) in candidates:
                raise ValueError(("mutation accepted", j))
        matched.append(tree)
    if len(matched) != 2 or matched[0] != matched[1]:
        raise ValueError("shared typed expression missing")
    print("Two unique AST/MIR matches, 12 rejected source mutations")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
