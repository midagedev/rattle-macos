#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check twenty-four comparison leaves from the proved compare_fixture.py executable."""
import argparse
import ctypes
import json
import subprocess
from pathlib import Path
import tempfile

from check import HERE, check
from compare_fixture import cases
from validate import Image, literal

IMPORTS = """
from ValidateLeaf.Compare use AcceptedCompare, ReturnsCompare, validateCompare, TrapsCompare, validateTrapCompare
"""


def proof(name, bits, op, words, trap):
    args = f"{bits} {op} {name}-words"
    site = " ".join(map(str, trap))
    return f"""
abbrev pub {name}-words : List ℕ
{name}-words = {literal(words)}

pub {name}-valid : AcceptedCompare {args}
{name}-valid = (refl, refl, refl)

pub {name}-result : ReturnsCompare {args}
{name}-result = validateCompare {args} {name}-valid

pub {name}-site : TrapAt {name}-words {site}
{name}-site = (refl, refl)

pub {name}-trap : TrapsCompare {name}-words {site}
{name}-trap = validateTrapCompare {args} {name}-valid {site} {name}-site
"""


def mutations(name, bits, op, words, trap):
    bad = {}

    def reject(label, ws, width=bits, tag=op):
        key = f"bad-{name}-{label}"
        bad[key] = (f"pub {key} : AcceptedCompare {width} {tag} {literal(ws)}\n"
                    f"{key} = (refl, refl, refl)\n")

    for label, index, mask in [
            ("argument", 9 if bits == 64 else 10, 65536),
            ("spill", -12, 32768), ("left", -11, 32768), ("right", -10, 32768),
            ("compare", -9, 1 << 29), ("cmp-width", -9, 1 << 31),
            ("operand", -9, 65536), ("invert", -8, 4096),
            ("cset", -8, 1024), ("dest", -8, 1), ("insert", -7, 32),
            ("normalize", -6, 1024), ("reload", -4, 32768),
            ("restore", -2, 32), ("return", -1, 32)]:
        changed = words.copy()
        changed[index] ^= mask
        reject(label, changed)
    reject("unnormalized", words[:-6] + words[-5:])
    if op >= 2:
        # Corresponding signed LT, LE, GT, GE use inverse GE, GT, LE, LT.
        cc = (10, 12, 13, 11)[op-2]
        reject("signed", words[:-8] + [0x1a9f07f1 + (cc << 12)] + words[-7:])
    if op == 5:
        reject("invalid", words, tag=6)
    if bits == 32:
        reject("unsupported", words, width=24)
    reject("operation", words, tag=(op+1) % 6)
    reject("width", words, width=8 if bits == 64 else 64)
    pc, target, ins = trap
    key = f"bad-{name}-trap"
    bad[key] = (f"pub {key} : TrapAt {literal(words)} {pc} {target+4} {ins}\n"
                f"{key} = (refl, refl)\n")
    return bad


def native(root, bodies):
    """Run the verified words with distinct upper-register bits and a minimal stack allowance."""
    asm = [".text"]
    for name, words in bodies.items():
        # Save X27 and LR, forward both raw operands and capture the state
        # through the saved output pointer.
        asm.extend([f".globl _test_{name}", f"_test_{name}:", "stp x29,x30,[sp,#-32]!",
                    "stp x27,x2,[sp,#16]", "mov x29,sp", "sub x27,sp,#112", f"bl L{name}",
                    "cset x3,ge", "mov x4,sp", "ldr x2,[sp,#24]", "stp x0,x1,[x2]",
                    "stp x6,x17,[x2,#16]", "stp x3,x4,[x2,#32]", "stp x29,x27,[x2,#48]",
                    "ldr x27,[sp,#16]", "ldp x29,x30,[sp],#32", "ret", f"L{name}:"])
        asm.extend(f".long {word:#x}" for word in words)
        gap = 20 + 4*(words[5] % (1 << 26)) - 4*len(words)
        if not 0 <= gap <= 1 << 20:
            raise ValueError("expected a nearby forward overflow branch")
        asm.extend([f".space {gap}", "brk #0"])
    (root/"compare.S").write_text("\n".join(asm)+"\n")
    lib = root/"compare.dylib"
    subprocess.run(["clang", "-arch", "arm64", "-dynamiclib", root/"compare.S", "-o", lib],
                   check=True)
    image = ctypes.CDLL(str(lib))
    u64 = ctypes.c_uint64
    row = (u64 * 8)()
    total = 0
    for name, bits, op in cases():
        run = getattr(image, "test_"+name)
        run.restype = None
        run.argtypes = [u64, u64, ctypes.POINTER(u64)]
        sign = 1 << (bits-1)
        mask = (1 << bits)-1
        edges = (0, 1, sign-1, sign, sign+1, mask-1, mask)
        for a in edges:
            for b in edges:
                x = a | (0x5555555555555555 & ~mask)
                y = b | (0xaaaaaaaaaaaaaaaa & ~mask)
                run(x, y, row)
                r = (a == b, a != b, a < b, a <= b, a > b, a >= b)[op]
                ge = (a ^ (1 << 63)) >= (b ^ (1 << 63))
                if row[:5] != [x, y, r, r, ge] or row[5] != row[6] or row[5] != row[7]+112:
                    raise ValueError((name, a, b, row[:]))
                total += 1
    print(f"{total} native comparisons with checked X0/X1, X6/X17, GE and frame registers")


def validate(root, image, suffix):
    project = json.loads((HERE/"antt-project.json").read_text())
    project["name"] = "CompareCertificates"
    for key, path in project["mounts"].items():
        project["mounts"][key] = str((HERE/path).resolve())
    project["mounts"]["ValidateLeaf"] = str(HERE)
    (root/"src").mkdir()
    (root/"antt-project.json").write_text(json.dumps(project))
    good, bad, bodies = [], {}, {}
    for name, bits, op in cases():
        site = image.trap(f"compare::{name}{suffix}")
        count = 22 if bits == 64 else 24
        words = [image.text[site[0]+4*i] for i in range(count)]
        bodies[name] = words
        good.append(proof(name, bits, op, words, site))
        bad.update(mutations(name, bits, op, words, site))
    check(root, IMPORTS + "\n".join(good))
    check(root, IMPORTS + "\n".join(bad.values()), bad)
    return bodies


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--direct", action="store_true", help="unproved source build")
    parser.add_argument("--native", action="store_true", help="run the checked instructions on Apple Silicon")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        bodies = validate(Path(tmp), Image(args.executable), "" if args.direct else ".thunk")
        if args.native:
            native(Path(tmp), bodies)
