#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare literal instructions, linked targets and actual execution on Apple Silicon."""
import argparse
import os
from pathlib import Path
import re
import runpy
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
RUNTIME = HERE.parents[2] / "compiler/backend/runtime/darwin"
section = runpy.run_path(str(HERE.parent / "M7-writes/measure.py"))["section"]

# Independent spellings for Apple's assembler. Mid literals use X16 even
# when the consumer is ADD W1,W0,W16. The minus literal is zero-extended.
CASES = {
    "ones": (0xffffffffffff1234, "movn x16, #0xedcb"),
    "shifted": (0xabcd000000000000, "movz x16, #0xabcd, lsl #48"),
    "mask": (0x00ff00ff00ff00ff, "orr x16, xzr, #0x00ff00ff00ff00ff"),
    "lanes": (0x0123456789abcdef, None),
    "shifted32": (0xabcd0000, "movz x16, #0xabcd, lsl #16"),
    "mask32": (0xffffff, "orr x16, xzr, #0xffffff"),
    "minus": (0xffffedcb, None),
    "signedmask": (0x1ffff, "orr x16, xzr, #0x1ffff"),
    "patched": (0xffff1234ffff5678, "movn x16, #0xa987\nmovk x16, #0x1234, lsl #32"),
}
NARROW = {"shifted32", "mask32", "minus", "signedmask"}
SIGNED = {"minus", "signedmask"}


def lead(name, d):
    return name in NARROW and (d == 1 or name not in SIGNED)


def oracle(work, old, d):
    parts = {}
    for name, (literal, short) in CASES.items():
        moves = []
        for shift in range(0, 64, 16):
            value = (literal >> shift) & 65535
            if value or not shift:
                op = "movk" if shift else "movz"
                moves.append(f"{op} x16, #{value}, lsl #{shift}")
        words = moves if old or not short else short.splitlines()
        # M6-tidy computes the result in X0 instead of X1. A W addition
        # doesn't need its argument extended first.
        if lead(name, d):
            words.insert(0, "mov w0, w0")
        words.append(f"add w{d}, w0, w16" if name in SIGNED else f"add x{d}, x0, x16")
        parts[name] = words
    source = work / "oracle.s"
    obj = work / "oracle.o"
    source.write_text(".text\n" + "".join(line+"\n" for part in parts.values() for line in part))
    subprocess.run(["cc", "-arch", "arm64", "-c", source, "-o", obj], check=True)
    data = bytes(section(obj.read_bytes()))
    pos = 0
    result = {}
    for name, part in parts.items():
        end = pos + 4*len(part)
        result[name] = data[pos:end]
        pos = end
    if pos != len(data):
        raise ValueError("unexpected assembler padding")
    return result


def inspect(path, expected, skip, d):
    symbols = subprocess.check_output(["nm", "-n", path], text=True)
    code = bytes(section(path.read_bytes()))
    base = int(re.search(r"^([0-9a-f]+) [Tt] app::main$", symbols, re.M)[1], 16)
    addresses = {}
    for name in [*CASES, "fallback"]:
        address, = re.findall(r"^([0-9a-f]+) [Tt] app::"+name+"$", symbols, re.M)
        offset = int(address, 16)-base
        if offset < 0 or not code.startswith(bytes.fromhex("fd7bbfa9 fd030091"), offset):
            raise ValueError((path, name, "expected entry relative to main at start of text"))
        if name == "fallback":
            end = code.index(bytes.fromhex("c0035fd6"), offset, offset+512)
            if not any(w & 0xffe0fc00 == 0x9ac00800
                       for w, in struct.iter_unpack("<I", code[offset:end])):
                raise ValueError(f"missing UDIV in fallback body: {path}")
            continue
        if name in skip:
            continue
        if not code.startswith(expected[name], offset+28):
            raise ValueError((path, name, expected[name].hex(), code[offset+28:offset+52].hex()))
        addresses[name] = offset+28+4*lead(name, d)
    return addresses


def test(compiler, mode, work):
    d = 0 if mode == "short" else 1
    expected = oracle(work, mode == "old", d)
    skip = {name for name, (_, asm) in CASES.items()
            if mode == "guard" and asm and asm.startswith(("movn", "orr"))}
    for label, flags in [("baseline", ["--baseline"]), ("native", ["-O3", "--whole-program"])]:
        obj = work / (label+".o")
        result = subprocess.run([compiler, "build", "--unproved", "--target", "aarch64-macos",
                                 "--threads", "1", "--crate-name", "app", "--output", obj, "--notes",
                                 *flags, "app="+str(HERE/"main.rt")], check=True, text=True,
                                env={**os.environ, "RATTLE_NATIVE_TRACE": "1"}, stderr=subprocess.PIPE)
        if label == "native":
            trace = dict((name, decision) for decision, name in re.findall(
                r"^native-arm64 (\S+) app::(\w+)$", result.stderr, re.M))
            decisions = {n: "frame" if n in skip else "selected" for n in CASES}
            if trace != {**decisions, "fallback": "mid", "main": "arity"}:
                raise ValueError(result.stderr)
            positions = inspect(obj, expected, skip, d)
        elif "native-arm64 " in result.stderr:
            raise ValueError(result.stderr)
        exe = work / label
        subprocess.run(["cc", "-arch", "arm64", obj, RUNTIME/"shim.c", RUNTIME/"threads.c",
                        "-o", exe], check=True)
        if label == "native" and inspect(exe, expected, skip, d) != positions:
            raise ValueError("linker moved functions")
        run = subprocess.run([exe], timeout=15, capture_output=True)
        if run.returncode != 42 or run.stdout or run.stderr:
            raise ValueError((label, run))
    # Prove the constant-bearing path actually ran. Replace its first
    # instruction with MOVZ X16,#1 in a separate, disposable object.
    for name, status in [("ones", 1), ("shifted", 2), ("mask", 3), ("signedmask", 9)]:
        if name in skip:
            continue
        bad = bytearray(obj.read_bytes())
        struct.pack_into("<I", section(bad), positions[name], 0xd2800030)
        broken = work / "damaged.o"
        broken.write_bytes(bad)
        probe = work / "damaged"
        subprocess.run(["cc", "-arch", "arm64", broken, RUNTIME/"shim.c", RUNTIME/"threads.c",
                        "-o", probe], check=True)
        if subprocess.run([probe], timeout=15).returncode != status:
            raise ValueError("missed damaged constant in "+name)
    words = sum(len(expected[n])//4 - 1 - lead(n, d) for n in positions)
    print(f"{mode}: {len(positions)} selected leaves, {words} literal words, "
          f"{len(skip)} adapter refusals, division fallback and both executions passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--mode", choices=["old", "guard", "short"], default="short")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        test(args.compiler.resolve(), args.mode, Path(tmp))
