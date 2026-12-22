#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Emit a standalone strict compare fixture with independent exact results."""
from pathlib import Path
import sys


def cases():
    for bits in (8, 16, 32, 64):
        for op, name in enumerate(("eq", "ne", "lt", "le", "gt", "ge")):
            yield f"{name}{bits}", bits, op


def fixture(folder):
    folder.mkdir(exist_ok=True)
    lib = ["// SPDX-License-Identifier: Apache-2.0", "#![total]"]
    app = [*lib, "fn main() -> u8 {"]
    for name, bits, op in cases():
        sign = ("==", "!=", "<", "<=", ">", ">=")[op]
        lib.append(f"pub fn {name}(x: u{bits}, y: u{bits}) -> bool {{ x {sign} y }}")
        hi = (1 << bits)-1
        for x, y in ((hi, hi), (hi, 0), (0, hi), (hi//3, 2*hi//3), (hi-1, hi-2), (1 << (bits-1), hi)):
            result = str((x == y, x != y, x < y, x <= y, x > y, x >= y)[op]).lower()
            app.append(f"    if compare::{name}({x}, {y}) != {result} {{ return {len(app)-2}; }}")
    (folder/"crates").write_text("compare compare/src/lib.rt std\napp app/src/main.rt std compare\n")
    (folder/"compare/src").mkdir(parents=True, exist_ok=True)
    (folder/"app/src").mkdir(parents=True, exist_ok=True)
    (folder/"compare/src/lib.rt").write_text("\n".join(lib)+"\n")
    (folder/"app/src/main.rt").write_text("\n".join(app)+"\n    0\n}\n")


if __name__ == "__main__":
    fixture(Path(sys.argv[1]))
