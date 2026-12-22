#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check eight minimum and maximum leaves from the proved select_fixture.py executable."""
import argparse
import ctypes
import json
import subprocess
from pathlib import Path
import tempfile

from check import HERE, check
from select_fixture import cases
from validate import Image, literal

IMPORTS = """
from ValidateLeaf.Select use AcceptedSelect, ReturnsSelect, validateSelect, TrapsSelect, validateTrapSelect
"""


def proof(name, bits, op, words, trap):
    args = f"{bits} {str(op).lower()} {name}-words"
    site = " ".join(map(str, trap))
    return f"""
abbrev pub {name}-words : List ℕ
{name}-words = {literal(words)}

pub {name}-valid : AcceptedSelect {args}
{name}-valid = (refl, refl)

pub {name}-result : ReturnsSelect {args}
{name}-result = validateSelect {args} {name}-valid

pub {name}-site : TrapAt {name}-words {site}
{name}-site = (refl, refl)

pub {name}-trap : TrapsSelect {name}-words {site}
{name}-trap = validateTrapSelect {args} {name}-valid {site} {name}-site
"""


def mutations(name, bits, op, words, trap):
    bad = {}

    def reject(label, ws, width=bits, tag=op):
        key = f"bad-{name}-{label}"
        bad[key] = (f"pub {key} : AcceptedSelect {width} {str(tag).lower()} {literal(ws)}\n"
                    f"{key} = (refl, refl)\n")

    for label, index, mask in [
            ("argument", 9 if bits == 64 else 10, 65536),
            ("spill", -21, 32768), ("left", -20, 32768), ("right", -19, 32768),
            ("compare", -18, 1 << 29), ("condition", -17, 4096),
            ("dest", -17, 1), ("insert", -16, 32), ("normalize", -15, 1024),
            ("guard-spill", -14, 32768), ("guard-source", -13, 32768),
            ("zero", -12, 1024), ("invert", -11, 1), ("edge", -11, 32),
            ("fallthrough", -10, 1), ("yes-operand", -9, 32768),
            ("yes-save", -8, 32768), ("join", -7, 1), ("no-operand", -6, 32768),
            ("no-save", -5, 32768), ("reload", -4, 32768),
            ("restore", -2, 32), ("return", -1, 32), ("frame", 2, 16384)]:
        changed = words.copy()
        changed[index] ^= mask
        reject(label, changed)
    reject("operation", words, tag=not op)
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
                    "stp x27,x2,[sp,#16]", "mov x29,sp", "sub x27,sp,#128", f"bl L{name}",
                    "cset x3,ge", "mov x4,sp", "ldr x2,[sp,#24]", "stp x0,x1,[x2]",
                    "stp x6,x17,[x2,#16]", "stp x3,x4,[x2,#32]", "stp x29,x27,[x2,#48]",
                    "ldr x27,[sp,#16]", "ldp x29,x30,[sp],#32", "ret", f"L{name}:"])
        asm.extend(f".long {word:#x}" for word in words)
        gap = 20 + 4*(words[5] % (1 << 26)) - 4*len(words)
        if not 0 <= gap <= 1 << 20:
            raise ValueError("expected a nearby forward overflow branch")
        asm.extend([f".space {gap}", "brk #0"])
    (root/"choose.S").write_text("\n".join(asm)+"\n")
    lib = root/"choose.dylib"
    subprocess.run(["clang", "-arch", "arm64", "-dynamiclib", root/"choose.S", "-o", lib],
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
                r = (max if op else min)(a, b)
                taken = a > b if op else a < b
                if row[:5] != [x, y, r, taken, True] or row[5] != row[6] or row[5] != row[7]+128:
                    raise ValueError((name, a, b, row[:]))
                total += 1
    print(f"{total} native choices with checked X0/X1, X6/X17, GE and frame registers")


def validate(root, image, suffix):
    project = json.loads((HERE/"antt-project.json").read_text())
    project["name"] = "SelectCertificates"
    for key, path in project["mounts"].items():
        project["mounts"][key] = str((HERE/path).resolve())
    project["mounts"]["ValidateLeaf"] = str(HERE)
    (root/"src").mkdir()
    (root/"antt-project.json").write_text(json.dumps(project))
    good, bad, bodies = [], {}, {}
    for name, bits, op in cases():
        site = image.trap(f"choose::{name}{suffix}")
        count = 31 if bits == 64 else 33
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
