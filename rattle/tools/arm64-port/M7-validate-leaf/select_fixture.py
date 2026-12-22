#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate unsigned choices with different true and false return values."""
from pathlib import Path
import sys


def cases():
    for bits in (8, 16, 32, 64):
        for greatest in (False, True):
            yield ("larger" if greatest else "smaller")+str(bits), bits, greatest


def fixture(folder):
    folder.mkdir(exist_ok=True)
    lib = ["// SPDX-License-Identifier: Apache-2.0", "#![total]"]
    app = [*lib, "fn main() -> u8 {"]
    for name, bits, greatest in cases():
        sign = ">" if greatest else "<"
        lib.append(f"pub fn {name}(x: u{bits}, y: u{bits}) -> u{bits} {{ if x {sign} y {{ x }} else {{ y }} }}")
        hi = (1 << bits)-1
        for x, y in ((hi, hi), (hi, 0), (0, hi), (hi//2, hi//2+1)):
            result = (max if greatest else min)(x, y)
            app.append(f"    if choose::{name}({x}, {y}) != {result} {{ return {len(app)-2}; }}")
    (folder/"crates").write_text("choose choose/src/lib.rt std\napp app/src/main.rt std choose\n")
    (folder/"choose/src").mkdir(parents=True, exist_ok=True)
    (folder/"app/src").mkdir(parents=True, exist_ok=True)
    (folder/"choose/src/lib.rt").write_text("\n".join(lib)+"\n")
    (folder/"app/src/main.rt").write_text("\n".join(app)+"\n    0\n}\n")


if __name__ == "__main__":
    fixture(Path(sys.argv[1]))
