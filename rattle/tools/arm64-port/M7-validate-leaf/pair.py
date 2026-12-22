#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check strict two-register operations, including caller and scratch registers."""
import json
from pathlib import Path
from random import Random
import struct
import subprocess
import tempfile

from check import HERE, check
from validate import Image, literal

IMPORTS = """
from std.Bool use true, false
from ValidateLeaf use TrapAt
from ValidateLeaf.Pair use AcceptedPair, ReturnsPair, validatePair, TrapsPair, validateTrapPair
"""


def cases():
    for bits in (8, 16, 32, 64):
        for op in ("plus", "minus"):
            yield f"{op}{bits}", bits, op == "minus"


def build(root):
    (root/"crates").write_text((HERE/"crates").read_text())
    lib, app = [], ["fn main() -> u8 {"]
    for i, (name, bits, sub) in enumerate(cases()):
        op = "-" if sub else "+"
        lib.append(f"pub fn {name}(x: u{bits}, y: u{bits}) -> u{bits} {{ x {op} y }}")
        hi = (1 << bits)-1
        for x, y in [(41, 7), (hi, 0), (hi-1, 1), (hi if sub else 0, hi)]:
            app.append(f"    if mylib::{name}({x}, {y}) != {x-y if sub else x+y} {{ return {i+1}; }}")
    (root/"lib.rt").write_text("\n".join(lib)+"\n")
    (root/"main.rt").write_text("\n".join(app)+"\n    0\n}\n")
    exe = root/"leaves"
    subprocess.run(["bash", HERE/"../../rattle-mac/build.sh", root/"crates",
                    "--self-link", "-o", exe], check=True)
    subprocess.run([exe], check=True)
    return Image(exe)


def proof(name, bits, sub, words, trap):
    args = f"{bits} {str(sub).lower()} {name}-words"
    site = " ".join(map(str, trap))
    return f"""
abbrev pub {name}-words : List ℕ
{name}-words = {literal(words)}

pub {name}-valid : AcceptedPair {args}
{name}-valid = (refl, refl)

pub {name}-result : ReturnsPair {args}
{name}-result = validatePair {args} {name}-valid

pub {name}-site : TrapAt {name}-words {site}
{name}-site = (refl, refl)

pub {name}-trap : TrapsPair {name}-words {site}
{name}-trap = validateTrapPair {args} {name}-valid {site} {name}-site
"""


def validate(root, image):
    project = json.loads((HERE/"antt-project.json").read_text())
    project["name"] = "PairCertificates"
    for key, path in project["mounts"].items():
        project["mounts"][key] = str((HERE/path).resolve())
    project["mounts"]["ValidateLeaf"] = str(HERE)
    (root/"src").mkdir()
    (root/"antt-project.json").write_text(json.dumps(project))
    good, bad, bodies = [], {}, []
    for name, bits, sub in cases():
        symbol = "mylib::" + name
        start = image.address(symbol)
        words = [image.text[start+4*i] for i in range(19 if bits == 64 else 21)]
        bodies.append(words)
        good.append(proof(name, bits, sub, words, image.trap(symbol)))
        for label, index, mask in [
                ("argument", 9 if bits == 64 else 10, 65536),
                ("spill", -9, 32768), ("left", -8, 32768), ("right", -7, 32768),
                ("opcode", -6, 1 << 30), ("flags", -6, 1 << 29),
                ("source", -6, 65536), ("dest", -6, 1),
                ("out", -5, 32768), ("reload", -4, 32768),
                ("restore", -2, 32), ("return", -1, 32)]:
            changed = words.copy()
            changed[index] ^= mask
            key = f"bad-{name}-{label}"
            bad[key] = (f"pub {key} : AcceptedPair {bits} {str(sub).lower()} {literal(changed)}\n"
                        f"{key} = (refl, refl)\n")
    check(root, IMPORTS + "\n".join(good))
    check(root, IMPORTS + "\n".join(bad.values()), bad)
    return bodies


def native(root, bodies):
    # Place each checked leaf verbatim and give its B the same displacement
    # to BRK as in the original. The test passes exactly the required room.
    asm = [".text"]
    funcs = []
    for i, words in enumerate(bodies):
        funcs.append(f"op{i}")
        asm.extend([f".globl _op{i}", f"_op{i}:", "stp x29,x30,[sp,#-32]!",
                    "stp x19,x27,[sp,#16]", "mov x29,sp", "mov x19,x0",
                    "ldp x0,x1,[x19]", "mov x6,#-1", "mov x17,#-1",
                    "sub x27,sp,#112", f"bl Lbody{i}", "cset x3,ge", "mov x4,sp",
                    "stp x0,x1,[x19]", "stp x6,x17,[x19,#16]", "stp x3,x4,[x19,#32]",
                    "stp x29,x27,[x19,#48]", "ldp x19,x27,[sp,#16]",
                    "ldp x29,x30,[sp],#32", "ret", f"Lbody{i}:"])
        asm.extend(f".long {w:#x}" for w in words)
        gap = 20 + 4*(words[5] % (1 << 26)) - 4*len(words)
        if not 0 <= gap <= 1 << 20:
            raise ValueError("expected nearby forward trap in the generated fixture")
        asm.extend([f".space {gap}", "brk #0"])
    (root/"probe.S").write_text("\n".join(asm)+"\n")
    decls = "\n".join(f"extern void {name}(uint64_t *);" for name in funcs)
    (root/"probe.c").write_text(f"""
#include <stdint.h>
#include <stdio.h>
{decls}
int main(void) {{
    void (*ops[])(uint64_t *) = {{ {', '.join(funcs)} }};
    uint64_t row[9];
    while (fread(row, 24, 1, stdin)) {{
        if (row[0] >= {len(funcs)}) return 1;
        ops[row[0]](row+1);
        if (fwrite(row+1, 64, 1, stdout) != 1) return 2;
    }}
    return ferror(stdin) != 0;
}}
""")
    exe = root/"probe"
    subprocess.run(["clang", "-arch", "arm64", "-Wall", "-Werror", "-O2", root/"probe.c",
                    root/"probe.S", "-o", exe], check=True)
    requests, expected = bytearray(), []
    rng = Random(17)
    sign64 = 1 << 63
    for i, (_, bits, sub) in enumerate(cases()):
        sign, mask = 1 << (bits-1), (1 << bits)-1
        edges = [0, 1, sign-1, sign, sign+1, mask-1, mask]
        pairs = [(x, y) for x in edges for y in edges]
        pairs.extend((rng.getrandbits(bits), rng.getrandbits(bits)) for _ in range(4096))
        for a, b in pairs:
            value = a-b if sub else a+b
            if not 0 <= value <= mask:
                continue
            x = a | (rng.getrandbits(64) & ~mask)
            y = b | (rng.getrandbits(64) & ~mask)
            left = a - 2*sign64 if a >= sign64 else a
            right = b - 2*sign64 if b >= sign64 else b
            ge = (left-right if sub else left+right) >= 0
            requests.extend(struct.pack("<3Q", i, x, y))
            expected.append((x, y, value, b, ge))
    data = subprocess.check_output([exe], input=requests)
    if len(data) != 64*len(expected):
        raise ValueError("truncated native responses")
    for i, row in enumerate(struct.iter_unpack("<8Q", data)):
        if row[:5] != expected[i] or row[5] != row[6] or row[5] != row[7]+112:
            raise ValueError((i, row, expected[i]))
    print(f"{len(expected)} direct native calls preserved inputs, frame and limit and returned expected X6, X17, GE")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        native(folder, validate(folder, build(folder)))
