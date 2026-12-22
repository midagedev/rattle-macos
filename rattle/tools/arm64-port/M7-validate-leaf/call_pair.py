#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Recheck one signed, direct, zero-argument u8 entry and a two-argument u8 leaf."""
import argparse
import ctypes
import json
from pathlib import Path
import subprocess
import tempfile

from check import HERE, check
from validate import Image, literal

IMPORTS = """
from std.Bool use true, false
from std.Path use ◌≡◌
from DarwinMemory use load, store
from ValidateLeaf use TrapAt
from ValidateLeaf.Pair use AcceptedPair
from ValidateLeaf.CallerPair use AcceptedCaller, CallReturns, validateCall, runCall, CallerTraps,
    validateCallerTrap, ChildTraps, validateChildTrap, CallMemory, validateMemory, outer, slideCaller
"""


def certificate(name, pc, dst, target, ins, caller, leaf, arg, sub, c):
    value = arg-c if sub else arg+c
    if not 0 <= value < 256:
        raise ValueError("strict u8 operation outside its domain")
    op = str(sub).lower()
    a = f"{arg} {c} {pc} {dst} {name}-caller"
    pair = f"{a} {op} {name}-leaf"
    return f"""
abbrev pub {name}-caller : List ℕ
{name}-caller = {literal(caller)}

abbrev pub {name}-leaf : List ℕ
{name}-leaf = {literal(leaf)}

pub {name}-a : AcceptedCaller {a}
{name}-a = (refl, refl, refl, refl, refl)

pub {name}-slid : AcceptedCaller {arg} {c} {pc+16384} {dst+16384} {name}-caller
{name}-slid = slideCaller {a} {name}-a 16384 omega omega

pub {name}-b : AcceptedPair 8 {op} {name}-leaf
{name}-b = (refl, refl)

pub {name}-return : CallReturns {pair}
{name}-return = validateCall {pair} {name}-a {name}-b

pub {name}-trap : CallerTraps {name}-caller {pc} {target} {ins}
{name}-trap = validateCallerTrap {a} {name}-a {target} {ins} (refl, refl)

pub {name}-inner : ChildTraps {arg} {c} {pc} {dst} {name}-caller {name}-leaf {target} {ins}
{name}-inner = validateChildTrap {pair} {name}-a {name}-b {target} {ins} (refl, refl)

pub {name}-memory : CallMemory {pair}
{name}-memory = validateMemory {pair} {name}-a {name}-b

pub {name}-result : (runCall {pc} {dst} {name}-caller {name}-leaf
    3888 4096 1234 5678 9012 704 3456 205 false (λ _. 13)).base.acc ≡ {value}
{name}-result = refl
"""


def native(pc, dst, target, caller, leaf, arg, c, result, *, frame=208, temp=None):
    """Replay the checked bodies with a register recorder in place of BRK."""
    asm = [".text", ".globl _probe", "_probe:", "stp x29,x30,[sp,#-48]!",
           "stp x19,x20,[sp,#16]", "str x27,[sp,#32]", "mov x19,sp",
           "mov x20,x0", "mov x29,sp", "sub x27,x19,x1", "mov x0,#291",
           "mov x1,#564", "mov x17,#837", "bl Lcaller", "Lpost:",
           "mov x3,#0", "b Lrecord"]
    # Relocate both functions and the observer by a single common slide.
    cursor = min(pc, dst, target)
    for base, label, words in sorted([(pc, "Lcaller", caller), (dst, "Lchild", leaf),
                                       (target, "Ltrap", None)]):
        if not 0 <= base-cursor <= 1 << 18 or (base-cursor) % 4:
            raise ValueError("expected nonoverlapping nearby, aligned fixture symbols")
        if base > cursor:
            asm.append(f".space {base-cursor}")
        asm.append(label+":")
        if words is None:
            # A single B within ±128 MiB occupies the same four bytes as BRK.
            asm.append("b Lfailed")
            cursor = base+4
        else:
            asm.extend(f".long {w:#x}" for w in words)
            cursor = base+4*len(words)
    asm.extend(["Lfailed:", "mov x3,#1", "Lrecord:", "cset x4,ge", "mov x5,sp",
                "sub x5,x19,x5", "sub x7,x19,x29", "adr x8,Lcaller", "sub x8,x30,x8",
                "adr x9,Lpost", "sub x9,x30,x9", "sub x10,x19,x6", "sub x11,x19,x27",
                "stp x0,x1,[x20]", "stp x6,x17,[x20,#16]", "stp x3,x4,[x20,#32]",
                "stp x5,x7,[x20,#48]", "stp x8,x9,[x20,#64]", "stp x10,x11,[x20,#80]",
                "mov sp,x19", "ldr x27,[sp,#32]", "ldp x19,x20,[sp,#16]",
                "ldp x29,x30,[sp],#48", "ret"])
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source, lib = root/"probe.S", root/"probe.dylib"
        source.write_text("\n".join(asm)+"\n")
        subprocess.run(["clang", "-arch", "arm64", "-dynamiclib", source, "-o", lib], check=True)
        run = ctypes.CDLL(str(lib)).probe
        word = ctypes.c_uint64
        run.argtypes = [ctypes.POINTER(word), word]
        run.restype = None
        x17 = c if temp is None else temp
        for room in [0, 95, 96, frame-1, frame, frame+1, 4096]:
            row = (word * 12)()
            run(row, room)
            outer = room < 96
            inner = 96 <= room < frame
            failed = outer or inner
            depth = 16 if outer else 112 if inner else 0
            expected = [291, 564] if outer else [arg, c]
            expected += [837 if failed else x17, int(failed), int(not failed), depth, depth]
            seen = row[:2]+row[3:8]
            link_ok = row[8] == 40 if inner else row[9] == 0
            result_ok = row[10] == (96 if outer else frame) if failed else row[2] == result
            if seen != expected or not link_ok or not result_ok or row[11] != room:
                raise ValueError((room, row[:], expected))
    print("Native replay passed both guards and return at seven stack limits")


def tests(exe, arg, sub, c, suffix, probe=False):
    subprocess.run(["codesign", "--verify", exe], check=True)
    image = Image(exe)
    main = "app::main"+suffix
    callee = ("pair::diff8" if sub else "pair::sum8")+suffix
    pc, target, ins = image.trap(main)
    dst = image.address(callee)
    caller = [image.text[pc+4*j] for j in range(16)]
    leaf = [image.text[dst+4*j] for j in range(21)]
    good = [certificate("actual", pc, dst, target, ins, caller, leaf, arg, sub, c)]
    # Independently vary signed BL direction, literal and arithmetic operation.
    # These words are synthetic controls, separate from the original image.
    for label, left, right, x, minus, y in [
            ("forward", 4096, 8192, 255, True, 255),
            ("reverse", 8192, 4096, 125, False, 130)]:
        outer, inner = caller.copy(), leaf.copy()
        outer[5] = 0x14000000 + (12288-left-20)//4
        outer[7] = 0xd2800000 + 32*x
        outer[8] = 0xd2800001 + 32*y
        outer[9] = 0x94000000 + ((right-left-36)//4 % (1 << 26))
        inner[5] = 0x14000000 + (12288-right-20)//4
        inner[15] = 0xeb1100c6 if minus else 0xab1100c6
        good.append(certificate(label, left, right, 12288, ins, outer, inner, x, minus, y))
    bad = {}

    def reject(label, a, base, child, ws, b=c):
        key = "bad-"+label
        bad[key] = (f"pub {key} : AcceptedCaller {a} {b} {base} {child} {literal(ws)}\n"
                    f"{key} = (refl, refl, refl, refl, refl)\n")

    for label, i, mask in [
            ("save", 0, 1), ("size", 2, 1 << 14), ("guard", 4, 1),
            ("trap-class", 5, 1 << 31), ("argument", 7, 32), ("mov-dest", 7, 1),
            ("shift", 7, 1 << 21), ("second", 8, 32), ("second-dest", 8, 1),
            ("second-shift", 8, 1 << 21), ("link", 9, 1 << 31), ("distance", 9, 1),
            ("sign", 9, 1 << 25), ("width", 10, 8192), ("store", 11, 32768),
            ("reload", 12, 32768), ("sp", 13, 32), ("lr", 14, 1024), ("ret", 15, 32)]:
        changed = caller.copy()
        changed[i] ^= mask
        reject(label, arg, pc, dst, changed)
    reject("slide", arg, pc+16384, dst, caller)
    reject("pc", arg, pc+4, dst, caller)
    reject("callee", arg, pc, dst+4, caller)
    reject("mir", arg ^ 1, pc, dst, caller)
    reject("truncated", arg, pc, dst, caller[:-1])
    altered = caller.copy()
    altered[7] = 0xd2800000 + 32*256
    reject("range", 256, pc, dst, altered)
    altered = caller.copy()
    altered[8] = 0xd2800001 + 32*256
    reject("range-second", arg, pc, dst, altered, 256)
    reject("mir-second", arg, pc, dst, caller, c ^ 1)
    reject("swapped", c, pc, dst, caller, arg)
    for label, base, ws in [("main", pc, caller), ("leaf", dst, leaf)]:
        key = "bad-trap-"+label
        bad[key] = (f"pub {key} : TrapAt {literal(ws)} {base} {target+4} {ins}\n"
                    f"{key} = (refl, refl)\n")
    # Exactly 208 bytes of headroom. Probe both FP/LR saves, operands
    # and return slots in the final word store, including untouched gaps.
    state = (f"(runCall {pc} {dst} actual-caller actual-leaf "
             "3888 4096 1234 5678 9012 704 3456 205 false (λ _. 13))")
    value = arg-c if sub else arg+c
    for index, (expr, expected) in enumerate([
            ("base.fp", 1234), ("base.sp", 4096), ("base.pc", 5678),
            ("base.lr", 5678), ("base.arg", arg), ("second", c), ("temp", c),
            ("base.mem 4080", 1234), ("base.mem 4088", 5678),
            ("base.mem 3984", 4080), ("base.mem 3992", pc+40),
            ("base.mem 3960", arg), ("base.mem 3952", c),
            ("base.mem 3944", value), ("base.mem 4056", value),
            ("base.mem 4096", 13), ("base.mem 3936", 13)]):
        good.append(f"pub actual-{index} : {state}.{expr} ≡ {expected}\nactual-{index} = refl\n")
    for label, expr, wrong in [("wrong-link", "base.mem 3992", pc+36),
                               ("wrong-arg", "base.mem 3952", arg),
                               ("wrong-result", "base.acc", value ^ 1)]:
        key = "bad-"+label
        bad[key] = (f"pub {key} : (runCall {pc} {dst} {literal(caller)} {literal(leaf)} "
                    f"3888 4096 1234 5678 9012 704 3456 205 false (λ _. 13)).{expr} ≡ {wrong}\n"
                    f"{key} = refl\n")
    # The link register must use the instruction after the second MOVZ and BL.
    raw = f"(outer {arg} {c} {pc} {str(sub).lower()} 4096 1234 5678 (λ _. 165))"
    probes = [("link", f"load 8 {raw} 3992", pc+40), ("left", f"load 8 {raw} 3960", arg),
              ("right", f"load 8 {raw} 3952", c), ("out", f"load 8 {raw} 3944", value),
              ("copy", f"load 8 {raw} 4056", value), ("below", f"{raw} 3943", 165),
              ("above", f"{raw} 4096", 165), ("padding", f"{raw} 3953", 0)]
    for label, expr, expected in probes:
        for key, val in [(f"bytes-{label}", expected), (f"bad-bytes-{label}", expected ^ 1)]:
            claim = f"pub {key} : {expr} ≡ {val}\nunfolding store load\n{key} = refl\n"
            if key.startswith("bad-"):
                bad[key] = claim
            else:
                good.append(claim)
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
    if probe:
        native(pc, dst, target, caller, leaf, arg, c, expected)
    print(f"signed call {pc:#x} -> {dst:#x}, returned {expected}, both traps at {target:#x}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--sum", action="store_true", help="check sum8(171,58) instead of diff8(231,64)")
    parser.add_argument("--direct", action="store_true", help="check the unproved baseline fixture")
    parser.add_argument("--native", action="store_true", help="probe both guards on Apple Silicon")
    args = parser.parse_args()
    x, y = (171, 58) if args.sum else (231, 64)
    tests(args.executable.resolve(), x, not args.sum, y, "" if args.direct else ".thunk", args.native)
