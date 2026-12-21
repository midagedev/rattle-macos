# SPDX-License-Identifier: Apache-2.0
"""Compare register byte packing against rustc's integer byte methods."""
import argparse
from pathlib import Path
import os
import re
import subprocess
import tempfile

import calls


def rust_bytes(work):
    rust = work/"bytes.rs"
    rust.write_text("""
fn main() {
    for n in [0u64, 1, u64::MAX, 0x8000000080000000, 0xfedcba9876543210,
              0x0100fe02cc77ddab, 0x8000000000000001, 0x55aa55aaee11ee11] {
        println!("{} {:?} {:?}", n as u32, (n as u32).to_le_bytes(), (n as u32).to_be_bytes());
        println!("{} {:?} {:?}", n, n.to_le_bytes(), n.to_be_bytes());
    }
}
""")
    subprocess.run(["rustc", rust, "-o", work/"rust"], check=True)
    return subprocess.check_output([work/"rust"], text=True).splitlines()


def generate(work):
    oracle = rust_bytes(work)
    source = []
    checks = []
    expected = set()
    for bits in (32, 64):
        n = bits // 8
        array = f"[u8; {n}]"
        names = list("abcdefgh"[:n])
        for order in ("le", "be"):
            indices = list(range(n))
            if order == "be":
                indices.reverse()
            pack = f"pack_{order}{bits}"
            expected.add(pack)
            parts = [f"(((x << {bits-8-i*8}) >> {bits-8}) as u8)" for i in indices]
            source.append(f"#[inline(never)]\nfn {pack}(x: u{bits}) -> {array} {{ [{', '.join(parts)}] }}")
            unpack = f"unpack_{order}{bits}"
            if bits == 32:
                expected.add(unpack)
                expr = " | ".join(f"(({names[i]} as u64) << {j*8})" for j, i in enumerate(indices))
                source.append(f"#[inline(never)]\nfn {unpack}(x: {array}) -> u32 {{ "
                              f"let [{', '.join(names)}] = x; ({expr}) as u32 }}")
            for line in oracle[(bits//32-1)::2]:
                value, le, be = re.fullmatch(r"(\d+) (\[.*?\]) (\[.*?\])", line).groups()
                seq = le if order == "le" else be
                lanes = seq[1:-1].split(", ")
                mismatch = " || ".join(f"{a} != {b}" for a, b in zip(names, lanes, strict=True))
                checks.append(f"let [{', '.join(names)}] = {pack}({value}); if {mismatch} {{ return 1; }}")
                if bits == 32:
                    checks.append(f"if {unpack}({seq}) != {value} {{ return 2; }}")
    # Duplicate a lane. The operation still produces four bytes but cannot
    # be replaced with an identity or reversal.
    source.append("""#[inline(never)]
fn duplicate(x: u32) -> [u8; 4] {
    [((x << 24) >> 24) as u8, ((x << 16) >> 24) as u8,
     ((x << 16) >> 24) as u8, (x >> 24) as u8]
}""")
    checks.append("let [a,b,c,d] = duplicate(0x12345678); "
                  "if a != 120 || b != 86 || c != 86 || d != 18 { return 3; }")
    path = work/"bytes.rt"
    path.write_text("\n".join(source) + "\nfn main() -> u8 {\n" + "\n".join(checks) + "\n42\n}\n")
    return path, expected


def test(work, compiler, mode, path, expected):
    inputs = [f"app={path}"]
    flags = ["--baseline"] if mode == "baseline" else ["--whole-program", "-O3"]
    obj = work/(mode+".o")
    result = subprocess.run([compiler, "build", "--threads", "3", "--crate-name", "app",
                             "--output", obj, "--unproved", "--target", "aarch64-macos",
                             *flags, "--notes", *inputs], capture_output=True, text=True, timeout=1200,
                            env={**os.environ, "RATTLE_NATIVE_TRACE": "1"})
    (work/(mode+".log")).write_text(result.stderr)
    if result.returncode:
        raise ValueError(result.stderr)
    calls.program(obj, 42)
    if mode == "candidate":
        if "experimental ARM64 O3 MIR:" not in result.stderr or ", 0 optimized machine functions" not in result.stderr:
            raise ValueError(("expected MIR optimization without machine replacements", result.stderr))
    if mode == "native":
        selected = set(re.findall(r"^native-arm64 selected app::(\w+)$", result.stderr, re.M))
        if selected != expected or "native-arm64 result-type app::duplicate" not in result.stderr:
            raise ValueError((selected, expected, result.stderr))
        data = bytearray(obj.read_bytes())
        text = calls.section(data)
        symbols = subprocess.check_output(["nm", "-n", obj], text=True)
        for name in expected:
            entries = re.findall(r"^([0-9a-fA-F]+) [Tt] app::" + name + "$", symbols, re.M)
            entry, = [int(a, 16) for a in entries if text[int(a, 16):int(a, 16)+4] == bytes.fromhex("fd7bbfa9")]
            call = entry + 28
            if name == "pack_be32":
                # Remove REV W0, W0. A non-palindromic value must fail.
                if text[call:call+4] != bytes.fromhex("0008c05a"):
                    raise ValueError("missing REV")
                text[call:call+4] = bytes.fromhex("1f2003d5")
        mutant = work/"mutant.o"
        mutant.write_bytes(data)
        calls.program(mutant, 1)
    print(mode, "passed 48 byte conversions and one duplicate-lane fallback", flush=True)


def compare(work, compiler, candidate):
    path, expected = generate(work)
    for mode in ("native", "baseline"):
        test(work, compiler, mode, path, expected)
    if candidate:
        test(work, candidate, "candidate", path, expected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--work", type=Path, help="keep the objects in a fresh directory")
    parser.add_argument("--candidate", type=Path, help="MIR-only compiler for candidate.o")
    args = parser.parse_args()
    if args.work:
        args.work.mkdir(parents=True)
        compare(args.work.resolve(), args.compiler, args.candidate)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            compare(Path(tmp), args.compiler, args.candidate)
