#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Validate a signed XOR entry and optional relinked AND/OR controls."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from call_pair import native
from check import HERE, check
from logical import mutations
from logical_fixture import fixture
from validate import Image, literal

IMPORTS = """
from std.Path use ◌≡◌
from DarwinMemory use load, store
from ValidateLeaf.Logical use AcceptedLogical
from ValidateLeaf.CallerPair use AcceptedCaller, CallerTraps, validateCallerTrap
from ValidateLeaf.CallerValue use outer
from ValidateLeaf.CallerLogical use CallReturns, validateCall, runCall, ChildTraps,
    validateChildTrap, CallMemory, validateMemory
"""


def generate(base):
    fixture(base)
    (base/"xor/src").mkdir(parents=True, exist_ok=True)
    (base/"xor.crates").write_text("logical logical/src/lib.rt std\napp xor/src/main.rt std logical\n")
    (base/"xor/src/main.rt").write_text(
        "// SPDX-License-Identifier: Apache-2.0\n#![total]\n\n"
        "fn main() -> u8 { logical::xor8(213, 118) }\n")


def cases(exe, leaves):
    subprocess.run(["codesign", "--verify", exe], check=True)
    image = Image(exe)
    pc, target, ins = image.trap("app::main.thunk")
    caller = [image.text[pc+4*i] for i in range(16)]
    dst = image.address("logical::xor8.thunk")
    yield "xor", 1, ins, (pc, dst, target, caller, [image.text[dst+4*i] for i in range(22)],
                          213, 118, 213 ^ 118)
    if leaves:
        subprocess.run(["codesign", "--verify", leaves], check=True)
        image = Image(leaves)
        for name, op, a, b, result in [("and", 0, 255, 0, 0), ("or", 2, 85, 170, 255)]:
            dst, target, ins = image.trap(f"logical::{name}8.thunk")
            leaf = [image.text[dst+4*i] for i in range(21 if op == 0 else 22)]
            # Only the caller is synthetic. Preserve every leaf word including its guard.
            pc = dst - 4096
            linked = caller.copy()
            linked[5] = 0x14000000 + (target-pc-20)//4
            linked[7:10] = [0xd2800000 + 32*a, 0xd2800001 + 32*b, 0x94000000 + (dst-pc-36)//4]
            yield name, op, ins, (pc, dst, target, linked, leaf, a, b, result)


def claims(name, op, ins, args, good, bad):
    pc, dst, target, caller, leaf, a, b, result = args
    parent = f"{a} {b} {pc} {dst} {name}-caller"
    args = f"{parent} {op} {name}-leaf"
    state = (f"(runCall {pc} {dst} {name}-caller {name}-leaf "
             "3888 4096 1234 5678 9012 704 3456 205 false (λ _. 13))")
    image_bytes = f"(outer {a} {b} {pc} {result} 4096 1234 5678 (λ _. 165))"
    good.append(f"""
abbrev pub {name}-caller : List ℕ
{name}-caller = {literal(caller)}

abbrev pub {name}-leaf : List ℕ
{name}-leaf = {literal(leaf)}

pub {name}-a : AcceptedCaller {parent}
{name}-a = (refl, refl, refl, refl, refl)

pub {name}-b : AcceptedLogical 8 {op} {name}-leaf
{name}-b = (refl, refl, refl)

pub {name}-return : CallReturns {args}
{name}-return = validateCall {args} {name}-a {name}-b

pub {name}-memory : CallMemory {args}
{name}-memory = validateMemory {args} {name}-a {name}-b

pub {name}-trap : CallerTraps {name}-caller {pc} {target} {ins}
{name}-trap = validateCallerTrap {parent} {name}-a {target} {ins} (refl, refl)

pub {name}-inner : ChildTraps {parent} {name}-leaf {target} {ins}
{name}-inner = validateChildTrap {args} {name}-a {name}-b {target} {ins} (refl, refl)

pub {name}-result : {state}.base.acc ≡ {result}
{name}-result = refl

""")
    for label, addr, expected in [("value", 3944, result), ("copy", 4056, result), ("lr", 3992, pc+40)]:
        for prefix, value in [("ok", expected), ("bad", expected ^ 1)]:
            key = f"{prefix}-{name}-{label}"
            claim = (f"pub {key} : load 8 {image_bytes} {addr} ≡ {value}\n"
                     f"unfolding load store\n{key} = refl\n")
            if prefix == "ok":
                good.append(claim)
            else:
                bad[key] = claim
    bad.update(mutations(name, 8, op, leaf, (dst, target, ins)))
    for label, index, mask in [("arg0", 7, 32), ("arg1", 8, 32), ("bl", 9, 1)]:
        changed = caller.copy()
        changed[index] ^= mask
        key = f"bad-{name}-{label}"
        bad[key] = (f"pub {key} : AcceptedCaller {a} {b} {pc} {dst} {literal(changed)}\n"
                    f"{key} = (refl, refl, refl, refl, refl)\n")


def test(exe, leaves, probe):
    good, bad = [], {}
    for name, op, ins, args in cases(exe, leaves):
        claims(name, op, ins, args, good, bad)
        if name == "xor" and subprocess.run([exe]).returncode != args[-1]:
            raise ValueError("signed XOR result")
        if probe:
            native(*args)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"src").mkdir()
        project = json.loads((HERE/"antt-project.json").read_text())
        project["name"] = "LogicalCalls"
        project["mounts"] = {k: str((HERE/v).resolve()) for k, v in project["mounts"].items()}
        project["mounts"]["ValidateLeaf"] = str(HERE)
        (root/"antt-project.json").write_text(json.dumps(project))
        check(root, IMPORTS + "\n".join(good))
        check(root, IMPORTS + "\n".join(bad.values()), bad)
    print(f"Accepted logical call proofs and rejected {len(bad)} mutations")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--generate", action="store_true")
    parser.add_argument("--leaves", type=Path)
    parser.add_argument("--native", action="store_true")
    args = parser.parse_args()
    if args.generate:
        generate(args.folder)
    else:
        test(args.folder.resolve()/"xor/p", args.leaves, args.native)
