# SPDX-License-Identifier: Apache-2.0
"""Check bitwise integer leaves through the full native compiler."""
from pathlib import Path
import operator
import os
import re
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent/"M6-bool"))
from check import calls, entry


def fixture(work):
    leaves, checks, names = [], [], {}
    for width in (32, 64):
        for op, symbol, action in [("and", "&", operator.and_), ("orr", "|", operator.or_),
                                   ("eor", "^", operator.xor)]:
            for mask in (0xfff, 0x1234):
                for side in ("left", "right"):
                    name = f"{op}_{width}_{mask}_{side}"
                    expr = f"{mask} {symbol} x" if side == "left" else f"x {symbol} {mask}"
                    leaves.append(f"#[inline(never)]\nfn {name}(x: u{width}) -> u{width} {{ {expr} }}")
                    names[name] = (op, width, mask)
                    for x in (0, 1, 0x1234, 0x80000000, 2**width-1):
                        checks.append(f"if {name}({x}) != {action(x, mask)} {{ return {len(names)}; }}")
    src = work/"logic.rt"
    src.write_text("\n".join(leaves+["fn main() -> u8 {"]+checks+["42", "}"]))
    return src, names


def build(work, compiler, mode, src, names):
    obj = work/(mode+".o")
    flags = ["--baseline"] if mode == "baseline" else ["-O3", "--whole-program"]
    result = subprocess.run([compiler, "build", "--unproved", "--threads", "3",
                             "--target", "aarch64-macos", "--crate-name", "app", "--output",
                             obj, "--notes", *flags, f"app={src}"], capture_output=True, text=True,
                            env={**os.environ, "RATTLE_NATIVE_TRACE": "1"}, check=True)
    (work/(mode+".log")).write_text(result.stderr)
    calls.program(obj, 42)
    if mode == "baseline":
        return
    selected = set(re.findall(r"^native-arm64 selected app::(\w+)$", result.stderr, re.M))
    if selected != set(names):
        raise ValueError((selected ^ set(names), result.stderr[:500]))
    text = calls.section(obj.read_bytes())
    symbols = subprocess.check_output(["nm", "-n", obj], text=True)
    overflow, = re.findall(r"^([0-9a-f]+) [Tt] _overflow$", symbols, re.M)
    result = {}
    for name in names:
        start, words = entry(text, symbols, name)
        # Linkage changes after even one leaf shrinks. Check the real target
        # before discarding only its relative displacement in comparisons.
        branch = words[5]
        displacement = ((branch & 0x3ffffff) ^ 0x2000000) - 0x2000000
        if branch >> 26 != 5 or start + 20 + 4*displacement != int(overflow, 16):
            raise ValueError(("wrong overflow target", name))
        words[5] = 0x14000000
        result[name] = words
    return result


def run(work, old, current):
    source, names = fixture(work)
    build(work, current, "baseline", source, names)
    before = build(work, old, "control", source, names)
    after = build(work, current, "native", source, names)
    changed = 0
    for name, (op, width, mask) in names.items():
        a, b = before[name], after[name]
        if mask == 0x1234:
            if a != b:
                raise ValueError(("changed register fallback", name))
            continue
        # N=1 for a single 64-bit element, rotation zero, run length 12.
        base = {"and": 0x12000000, "orr": 0x32000000, "eor": 0x52000000}[op]
        want = base | (0x80400000 if width == 64 else 0) | 11 << 10
        hits = [i for i, w in enumerate(b) if w & 0xfffffc00 == want]
        if len(hits) != 1 or len(a) != len(b)+1:
            raise ValueError((name, hex(want), list(map(hex, b))))
        i, = hits
        if a[:i] != b[:i] or a[i] != 0xd281fff0 or a[i+2:] != b[i+1:]:
            raise ValueError(("unexpected surrounding instructions", name))
        changed += 1
    print(f"{changed} shorter leaves, {len(names)-changed} unchanged fallbacks, 120 checks per executable")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), *map(Path, sys.argv[1:]))
