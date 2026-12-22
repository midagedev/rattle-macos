#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate or validate the three signed min/max calls described in CALL_SELECT.md."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from call_pair import native
from check import HERE, check
from select_fixture import fixture
from validate import Image, literal

CASES = {"left": (False, 37, 190), "right": (True, 37, 190), "tie": (False, 171, 171)}
IMPORTS = """
from std.Path use ◌≡◌
from DarwinMemory use load, store
from ValidateLeaf.Select use AcceptedSelect
from ValidateLeaf.CallerPair use AcceptedCaller, CallerTraps, validateCallerTrap
from ValidateLeaf.CallerSelect use CallReturns, validateCall, runCall, ChildTraps,
    validateChildTrap, CallMemory, validateMemory, outer
"""


def generate(base):
    # Emit the exact same choose library as the standalone leaf test.
    fixture(base)
    for name, (greatest, a, b) in CASES.items():
        (base/name/"src").mkdir(parents=True, exist_ok=True)
        (base/(name+".crates")).write_text(
            f"choose choose/src/lib.rt std\napp {name}/src/main.rt std choose\n")
        symbol = "larger8" if greatest else "smaller8"
        (base/name/"src/main.rt").write_text(
            "// SPDX-License-Identifier: Apache-2.0\n#![total]\n\n"
            f"fn main() -> u8 {{ choose::{symbol}({a}, {b}) }}\n")


def cases(base, name, good, bad, probes):
    greatest, a, b = CASES[name]
    take = int(a > b if greatest else a < b)
    result = (max if greatest else min)(a, b)
    exe = base/name/"p"
    subprocess.run(["codesign", "--verify", exe], check=True)
    image = Image(exe)
    pc, target, ins = image.trap("app::main.thunk")
    child = "larger8" if greatest else "smaller8"
    dst = image.address(f"choose::{child}.thunk")
    caller = [image.text[pc+4*i] for i in range(16)]
    leaf = [image.text[dst+4*i] for i in range(33)]
    flag = str(greatest).lower()
    parent = f"{a} {b} {pc} {dst} {name}-caller"
    args = f"{parent} {flag} {name}-leaf"
    state = (f"(runCall {pc} {dst} {name}-caller {name}-leaf "
             "3872 4096 1234 5678 9012 704 3456 205 false (λ _. 13))")
    image_bytes = f"(outer {a} {b} {pc} {flag} 4096 1234 5678 (λ _. 165))"
    good.append(f"""
abbrev pub {name}-caller : List ℕ
{name}-caller = {literal(caller)}

abbrev pub {name}-leaf : List ℕ
{name}-leaf = {literal(leaf)}

pub {name}-a : AcceptedCaller {parent}
{name}-a = (refl, refl, refl, refl, refl)

pub {name}-b : AcceptedSelect 8 {flag} {name}-leaf
{name}-b = (refl, refl)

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

pub {name}-arm : {state}.temp ≡ {take}
{name}-arm = refl
""")
    for label, addr, expected in [("left", 3960, a), ("right", 3952, b), ("flag", 3936, take),
                                  ("value", 3944, result), ("copy", 4056, result), ("lr", 3992, pc+40)]:
        for prefix, value in [("ok", expected), ("bad", expected ^ 1)]:
            key = f"{prefix}-{name}-{label}"
            claim = (f"pub {key} : load 8 {image_bytes} {addr} ≡ {value}\n"
                     f"unfolding load store\n{key} = refl\n")
            if prefix == "ok":
                good.append(claim)
            else:
                bad[key] = claim
    for label, index, mask in [("cmp", 16, 4096), ("arm", 22, 1), ("join", 26, 1),
                               ("spill", 19, 32768), ("slot", 25, 32768), ("ret", 32, 32)]:
        changed = leaf.copy()
        changed[index] ^= mask
        key = f"bad-{name}-{label}"
        bad[key] = f"pub {key} : AcceptedSelect 8 {flag} {literal(changed)}\n{key} = (refl, refl)\n"
    for label, index, mask in [("arg0", 7, 32), ("arg1", 8, 32), ("bl", 9, 1)]:
        changed = caller.copy()
        changed[index] ^= mask
        key = f"bad-{name}-{label}"
        bad[key] = (f"pub {key} : AcceptedCaller {a} {b} {pc} {dst} {literal(changed)}\n"
                    f"{key} = (refl, refl, refl, refl, refl)\n")
    probes.append((exe, (pc, dst, target, caller, leaf, a, b, result), take))


def test(base, names, probe):
    good, bad, probes = [], {}, []
    for name in names:
        cases(base, name, good, bad, probes)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"src").mkdir()
        project = json.loads((HERE/"antt-project.json").read_text())
        project["name"] = "SelectCalls"
        project["mounts"] = {k: str((HERE/v).resolve()) for k, v in project["mounts"].items()}
        project["mounts"]["ValidateLeaf"] = str(HERE)
        (root/"antt-project.json").write_text(json.dumps(project))
        check(root, IMPORTS + "\n".join(good))
        check(root, IMPORTS + "\n".join(bad.values()), bad)
    for exe, args, take in probes:
        observed = subprocess.run([exe]).returncode
        if observed != args[-1]:
            raise ValueError((exe, observed, args[-1]))
        if probe:
            native(*args, frame=224, temp=take)
        print(f"{exe.parent.name} returned {observed}, X17 expected {take}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--generate", action="store_true")
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--native", action="store_true")
    args = parser.parse_args()
    if args.generate:
        generate(args.folder)
    else:
        test(args.folder.resolve(), [args.case] if args.case else CASES, args.native)
