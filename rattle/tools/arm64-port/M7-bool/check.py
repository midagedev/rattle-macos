# SPDX-License-Identifier: Apache-2.0
"""Validate the boolean selection fold against clang, Apple Silicon and AnTT."""
import argparse
from collections import Counter
import ctypes
import json
import os
import re
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "M7-writes"))
from measure import section

CC = {0: "eq", 1: "ne", 2: "hs", 3: "lo", 6: "vs", 7: "vc", 8: "hi", 9: "ls",
      10: "ge", 11: "lt", 12: "gt", 13: "le"}


def oracle(cc, flags):
    n, z, c, v = (bool(flags & x) for x in (8, 4, 2, 1))
    return int({0: z, 1: not z, 2: c, 3: not c, 6: v, 7: not v, 8: c and not z, 9: not c or z,
                10: n == v, 11: n != v, 12: not z and n == v, 13: z or n != v}[cc])


def native(root):
    asm = [".text", ".p2align 2"]
    for cc, mnemonic in CC.items():
        for mode in ("old", "new"):
            name = f"_{mode}_{cc}"
            asm.extend([f".globl {name}", name + ":", "mov x6, x0", "msr nzcv, x1"])
            if mode == "old":
                asm.extend([f"cset w17, {mnemonic}", "bfxil x6, x17, #0, #8", "ubfx x6, x6, #0, #8"])
            else:
                asm.append(f"cset w6, {mnemonic}")
            asm.extend(["mrs x1, nzcv", "str x1, [x2]", "mov x0, x6", "ret"])
    (root/"bool.s").write_text("\n".join(asm) + "\n")
    subprocess.run(["clang", "-arch", "arm64", "-c", "bool.s", "-o", "bool.o"], cwd=root, check=True)
    subprocess.run(["clang", "-arch", "arm64", "-dynamiclib", "bool.o", "-o", "bool.dylib"],
                   cwd=root, check=True)
    code = section((root/"bool.o").read_bytes())
    if len(code) != 64 * len(CC):
        raise ValueError("unexpected padding in assembler fixture")
    lib = ctypes.CDLL(str(root/"bool.dylib"))
    u64 = ctypes.c_uint64
    words = {}
    count = 0
    for i, cc in enumerate(CC):
        words[cc] = struct.unpack_from("<3I", code, 64*i+8) + struct.unpack_from("<I", code, 64*i+44)
        for mode in ("old", "new"):
            fn = getattr(lib, f"{mode}_{cc}")
            fn.argtypes = [u64, u64, ctypes.POINTER(u64)]
            fn.restype = u64
            for flags in range(16):
                for x in (0, 1, 255, 256, 2**32, 2**63, 0xdeadbeef87654321, 2**64-1):
                    after = u64(1)
                    result = fn(x, flags << 28, ctypes.byref(after))
                    if result != oracle(cc, flags) or after.value != flags << 28:
                        raise ValueError((cc, mode, flags, x, result, after.value))
                    count += 1
    print(count, "native executions including NZCV readback", flush=True)
    return words


def prove(root, words):
    src = root/"src"
    src.mkdir()
    project = json.loads((HERE/"antt-project.json").read_text())
    project["mounts"] = {k: str((HERE/v).resolve()) for k, v in project["mounts"].items()}
    (root/"antt-project.json").write_text(json.dumps(project))
    model = (HERE/"src/Lib.antt").read_text()
    encoder = HERE.parents[2]/"compiler/backend/arm64/assembler/src/encode.rt"
    source = encoder.read_text().split("pub fn number(r: Register) -> u32 {", 1)[1].split("\n}", 1)[0]
    mapping = re.findall(r"Register::(R\w+) => (SP|\d+),", source)
    actual = {reg: 31 if value == "SP" else int(value) for reg, value in mapping}
    expected = {reg: int(value) for reg, value in re.findall(r"^physical (R\w+) = (\d+)$", model, re.M)}
    if len(mapping) != 16 or len(actual) != 16 or actual != expected:
        raise ValueError(("check register assignments", actual, expected))
    wrong = model
    for cc, group in words.items():
        claim = f"pub cc-{cc} : Equivalent {cc} " + " ".join(hex(w) for w in group)
        if model.count(claim) != 1:
            raise ValueError(claim)
        k = list(CC).index(cc) % 4
        word = group[k]
        wrong = wrong.replace(claim, claim.replace(hex(word), hex(word ^ (4096 if k in (0, 3) else 32))))
    for negative, text in [(False, model), (True, wrong)]:
        (src/"Lib.antt").write_text(text)
        cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-cache", "--no-advice", "src/Lib.antt"]
        p = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=900)
        log = p.stdout + p.stderr
        if not negative:
            if p.returncode or "0 with holes" not in log:
                raise ValueError(log[:1200])
            print(log, flush=True)
        elif p.returncode != 1 or any(f"in `cc-{cc}`" not in log for cc in CC):
            raise ValueError(log[:1200])
        else:
            print("Rejected", len(CC), "condition or operand mutations")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--object", type=Path, help="count exact old triples in Mach-O text")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        words = native(Path(tmp))
        if args.object:
            data = section(args.object.read_bytes())
            histogram = Counter(struct.iter_unpack("<I", data))
            values = [x for x, in struct.iter_unpack("<I", data)]
            triples = Counter(zip(values, values[1:], values[2:]))
            print("Old triples", sum(triples[g[:3]] for g in words.values()),
                  "CSET W6 words", sum(histogram[g[3:]] for g in words.values()), flush=True)
        prove(Path(tmp), words)


if __name__ == "__main__":
    main()
