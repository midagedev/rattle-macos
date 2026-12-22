#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Recheck one signed, direct, zero-argument u8 entry and a strict u8 leaf."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from check import HERE, check
from validate import Image, literal

IMPORTS = """
from std.Bool use true, false
from std.Path use ◌≡◌
from ValidateLeaf use AcceptedOp, TrapAt
from ValidateLeaf.Caller use AcceptedCaller, CallReturns, validateCall, runCall, CallerTraps,
    validateCallerTrap, ChildTraps, validateChildTrap
"""


def certificate(name, pc, dst, target, ins, caller, leaf, arg, sub, c):
    value = arg-c if sub else arg+c
    if not 0 <= value < 256:
        raise ValueError("strict u8 operation outside its domain")
    op = f"{str(sub).lower()} {c}"
    a = f"{arg} {pc} {dst} {name}-caller"
    pair = f"{a} {op} {name}-leaf"
    return f"""
abbrev pub {name}-caller : List ℕ
{name}-caller = {literal(caller)}

abbrev pub {name}-leaf : List ℕ
{name}-leaf = {literal(leaf)}

pub {name}-a : AcceptedCaller {a}
{name}-a = (refl, refl, refl, refl)

pub {name}-b : AcceptedOp {op} {name}-leaf
{name}-b = (refl, refl)

pub {name}-return : CallReturns {pair}
{name}-return = validateCall {pair} {name}-a {name}-b

pub {name}-trap : CallerTraps {name}-caller {pc} {target} {ins}
{name}-trap = validateCallerTrap {a} {name}-a {target} {ins} (refl, refl)

pub {name}-inner : ChildTraps {arg} {pc} {dst} {name}-caller {name}-leaf {target} {ins}
{name}-inner = validateChildTrap {pair} {name}-a {name}-b {target} {ins} (refl, refl)

pub {name}-result : (runCall {pc} {dst} {name}-caller {name}-leaf
    3888 4096 1234 5678 9012 3456 false (λ _. 13)).acc ≡ {value}
{name}-result = refl
"""


def tests(exe, arg, sub, c, callee):
    subprocess.run(["codesign", "--verify", exe], check=True)
    image = Image(exe)
    main = "app::main.thunk"
    pc, target, ins = image.trap(main)
    dst = image.address(callee)
    caller = [image.text[pc+4*j] for j in range(15)]
    leaf = image.words(callee)
    good = [certificate("actual", pc, dst, target, ins, caller, leaf, arg, sub, c)]
    # Independently vary signed BL direction, literal and arithmetic operation.
    # These words are synthetic controls, separate from the original image.
    for label, left, right, x, minus, y in [
            ("forward", 4096, 8192, 255, True, 255),
            ("reverse", 8192, 4096, 125, False, 130)]:
        outer, inner = caller.copy(), leaf.copy()
        outer[5] = 0x14000000 + (12288-left-20)//4
        outer[7] = 0xd2800000 + 32*x
        outer[8] = 0x94000000 + ((right-left-32)//4 % (1 << 26))
        inner[5] = 0x14000000 + (12288-right-20)//4
        inner[11] = (0xf10000c6 if minus else 0xb10000c6) + y*1024
        good.append(certificate(label, left, right, 12288, ins, outer, inner, x, minus, y))
    bad = {}

    def reject(label, a, base, child, ws):
        key = "bad-"+label
        bad[key] = (f"pub {key} : AcceptedCaller {a} {base} {child} {literal(ws)}\n"
                    f"{key} = (refl, refl, refl, refl)\n")

    for label, i, mask in [
            ("save", 0, 1), ("size", 2, 1 << 14), ("guard", 4, 1),
            ("trap-class", 5, 1 << 31), ("argument", 7, 32), ("mov-dest", 7, 1),
            ("shift", 7, 1 << 21), ("link", 8, 1 << 31), ("distance", 8, 1),
            ("sign", 8, 1 << 25), ("width", 9, 8192), ("store", 10, 32768),
            ("reload", 11, 32768), ("sp", 12, 32), ("lr", 13, 1024), ("ret", 14, 32)]:
        changed = caller.copy()
        changed[i] ^= mask
        reject(label, arg, pc, dst, changed)
    reject("pc", arg, pc+4, dst, caller)
    reject("callee", arg, pc, dst+4, caller)
    reject("mir", arg ^ 1, pc, dst, caller)
    reject("truncated", arg, pc, dst, caller[:-1])
    altered = caller.copy()
    altered[7] = 0xd2800000 + 32*256
    reject("range", 256, pc, dst, altered)
    for label, base, ws in [("main", pc, caller), ("leaf", dst, leaf)]:
        key = "bad-trap-"+label
        bad[key] = (f"pub {key} : TrapAt {literal(ws)} {base} {target+4} {ins}\n"
                    f"{key} = (refl, refl)\n")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"src").mkdir()
        project = json.loads((HERE/"antt-project.json").read_text())
        project["name"] = "CallerCertificates"
        for key, path in project["mounts"].items():
            project["mounts"][key] = str((HERE/path).resolve())
        project["mounts"]["ValidateLeaf"] = str(HERE)
        (root/"antt-project.json").write_text(json.dumps(project))
        check(root, IMPORTS + "\n".join(good))
        check(root, IMPORTS + "\n".join(bad.values()), bad)
    expected = arg-c if sub else arg+c
    observed = subprocess.run([exe]).returncode
    if observed != expected:
        raise ValueError(f"expected process exit {expected}, got {observed}")
    print(f"signed call {pc:#x} -> {dst:#x}, returned {expected}, both traps at {target:#x}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--argument", type=int, default=41)
    parser.add_argument("--constant", type=int, default=1)
    parser.add_argument("--subtract", action="store_true")
    parser.add_argument("--callee", default="mylib::next.thunk")
    args = parser.parse_args()
    tests(args.executable.resolve(), args.argument, args.subtract, args.constant, args.callee)
