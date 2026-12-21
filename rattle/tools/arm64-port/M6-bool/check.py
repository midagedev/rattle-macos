# SPDX-License-Identifier: Apache-2.0
"""Check full-width Boolean lowering and the guarded native integer selector."""
import argparse
import operator
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent/"M6-native"))
import calls

# CC is the semantic ARM condition. CSINC encodes the opposite condition.
conditions = [
    ("eq", "==", 0), ("ne", "!=", 1), ("hs", ">=", 2), ("lo", "<", 3),
    ("hi", ">", 8), ("ls", "<=", 9), ("ge", ">=", 10), ("lt", "<", 11),
    ("gt", ">", 12), ("le", "<=", 13),
]
# Operation, test argument and result, instruction modulo Rd and Rn.
ops = {
    "plus": ("u64", "x + 4095", 1, 4096, 0x913ffc00),
    "minus": ("u32", "x - 4096", 8192, 4096, 0xd1400400),
    "left": ("u32", "x << 5", 134217729, 32, 0x531b6800),
    "right": ("u64", "x >> 12", 12345, 3, 0xd34cfc00),
    "signed": ("i64", "x >> 3", -9, -2, 0x9343fc00),
}


def fixture(work):
    leaves = []
    checks = []
    for name, op, cc in conditions:
        ty = "i64" if cc >= 10 else "u64"
        leaves.append(f"#[inline(never)]\nfn cmp_{name}(x: {ty}, y: {ty}) -> bool {{ x {op} y }}")
        high = (1 << (63 if ty == "i64" else 64))-1
        low = -high if ty == "i64" else 0
        for x, y in [(0, 0), (1, 0), (0, 1), (low, high), (high, low), (high, high)]:
            compare = {"==": operator.eq, "!=": operator.ne, "<": operator.lt, ">": operator.gt,
                       "<=": operator.le, ">=": operator.ge}[op]
            expected = str(compare(x, y)).lower()
            checks.append(f"if cmp_{name}({x}, {y}) != {expected} {{ return {cc+1}; }}")
    for i, (name, (ty, expr, arg, expected, _)) in enumerate(ops.items()):
        leaves.append(f"#[inline(never)]\nfn {name}(x: {ty}) -> {ty} {{ {expr} }}")
        checks.append(f"if {name}({arg}) != {expected} {{ return {30+i}; }}")
    source = work/"bool.rt"
    source.write_text("\n".join(leaves) + "\nfn main() -> u8 {\n" + "\n".join(checks) + "\n42\n}\n")
    return source


def build(work, compiler, source, mode):
    obj = work/(mode+".o")
    flags = {"baseline": ["--baseline"], "dev": [], "native": ["-O3", "--whole-program"],
             "control": ["-O3", "--whole-program"]}[mode]
    result = subprocess.run([compiler, "build", "--unproved", "--threads", "3",
                             "--target", "aarch64-macos", "--crate-name", "app",
                             "--output", obj, "--notes", *flags, f"app={source}"],
                            capture_output=True, text=True, timeout=300,
                            env={**os.environ, "RATTLE_NATIVE_TRACE": "1"})
    (work/(mode+".log")).write_text(result.stderr)
    if result.returncode:
        raise ValueError(result.stderr)
    calls.program(obj, 42)
    if mode == "native":
        selected = set(re.findall(r"^native-arm64 selected app::(\w+)$", result.stderr, re.M))
        if selected != set(ops):
            raise ValueError((selected, result.stderr))
    return obj


def entry(text, symbols, name):
    positions = re.findall(r"^([0-9a-f]+) [Tt] app::" + name + "$", symbols, re.M)
    start, = [int(a, 16) for a in positions if text[int(a, 16):int(a, 16)+4] == bytes.fromhex("fd7bbfa9")]
    end = bytes(text).index(bytes.fromhex("c0035fd6"), start, start+512)+4
    return start, [v for v, in struct.iter_unpack("<I", text[start:end])]


def cset(cc, rd):
    return 0x1a9f07e0 | ((cc ^ 1) << 12) | rd


def old(cc):
    return [cset(cc, 17), 0xb3401e26, 0xd3401cc6]


def verify(obj, native):
    data = bytearray(obj.read_bytes())
    text = calls.section(data)
    symbols = subprocess.check_output(["nm", "-n", obj], text=True)
    for name, _, cc in conditions:
        start, words = entry(text, symbols, "cmp_"+name)
        pattern = [cset(cc, 6)] if native else old(cc)
        hits = [i for i in range(len(words)) if words[i:i+len(pattern)] == pattern]
        if len(hits) != 1:
            raise ValueError((obj.name, name, [hex(w) for w in words]))
        at, = hits
        if native and cc == 0:
            # Invert EQ in a disposable copy. The first test compares zero with itself.
            struct.pack_into("<I", text, start+4*at, cset(1, 6))
            mutant = obj.with_name("inverted.o")
            mutant.write_bytes(data)
            calls.program(mutant, 1)
    if native:
        for name, (_, _, _, _, want) in ops.items():
            _, words = entry(text, symbols, name)
            if not any(w & 0xfffffc00 == want for w in words[7:]):
                raise ValueError((name, hex(want), [hex(w) for w in words]))
    print(obj.stem, "passed ten Boolean leaves and five arithmetic/shift leaves", flush=True)


def check(work, compiler, control):
    source = fixture(work)
    for mode in ("baseline", "dev", "native"):
        obj = build(work, compiler, source, mode)
        verify(obj, mode == "native")
    if control:
        verify(build(work, control, source, "control"), False)
        for mode in ("baseline", "dev"):
            other = work/("control-"+mode)
            other.mkdir()
            previous = build(other, control, source, mode)
            if previous.read_bytes() != (work/(mode+".o")).read_bytes():
                raise ValueError(f"{mode} changed relative to control compiler")
            print(mode, "identical to control", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--control", type=Path, help="archive before direct CSET")
    parser.add_argument("--work", type=Path)
    args = parser.parse_args()
    if args.work:
        args.work.mkdir(parents=True)
        check(args.work.resolve(), args.compiler, args.control)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            check(Path(tmp), args.compiler, args.control)
