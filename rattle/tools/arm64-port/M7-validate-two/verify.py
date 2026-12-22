#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the two-call signed fixture, its relocated words and optional negative controls."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
LEAF = HERE.parent / "M7-validate-leaf"
sys.path.insert(0, str(LEAF))
from validate import Image, literal

sys.path.insert(0, str(HERE.parent / "M7-validate"))
from check import inputs, stage, symbols


def replay(pc, dst, target, caller, leaf):
    # Instrument the exceptional exit only. LR is compared to the caller
    # return address on normal return and at the first BL on child overflow.
    lines = [".text", ".globl _probe", "_probe:", "stp x29,x30,[sp,#-48]!",
             "stp x19,x20,[sp,#16]", "str x27,[sp,#32]", "mov x19,sp", "mov x29,sp",
             "mov x20,x0", "sub x27,x19,x1", "mov x0,#291", "bl Lcaller",
             "Lpost:", "mov x2,#0", "adr x3,Lpost", "b Lrecord"]
    cursor = min(pc, dst, target)
    for address, name, words in sorted([(pc, "Lcaller", caller), (dst, "Lchild", leaf),
                                        (target, "Ltrap", None)]):
        if not 0 <= address - cursor < 262144 or (address - cursor) % 4:
            raise ValueError("expected nearby nonoverlapping text spans")
        if address != cursor:
            lines.append(f".space {address-cursor}")
        lines.append(name + ":")
        if words is None:
            lines.append("b Lfailed")
            cursor = address + 4
        else:
            lines.extend(f".long {word:#x}" for word in words)
            cursor = address + 4*len(words)
    lines.extend(["Lfailed:", "mov x2,#1", "adr x3,Lpost", "adr x9,Lcaller",
                  "sub x6,x19,x6", "mrs x10,nzcv", "cmp x6,#224", "csel x3,x9,x3,eq", "msr nzcv,x10",
                  "Lrecord:", "sub x3,x30,x3", "mov x4,sp", "sub x4,x19,x4",
                  "sub x5,x19,x29", "cset x7,ge", "sub x8,x19,x27",
                  "stp x0,x6,[x20]", "stp x2,x3,[x20,#16]", "stp x4,x5,[x20,#32]",
                  "stp x7,x8,[x20,#48]", "mov sp,x19", "ldr x27,[sp,#32]",
                  "ldp x19,x20,[sp,#16]", "ldp x29,x30,[sp],#48", "ret"])
    with tempfile.TemporaryDirectory() as folder:
        src, lib = Path(folder)/"probe.S", Path(folder)/"probe.dylib"
        src.write_text("\n".join(lines)+"\n")
        subprocess.run(["clang", "-arch", "arm64", "-dynamiclib", src, "-o", lib], check=True)
        run = ctypes.CDLL(str(lib)).probe
        word = ctypes.c_uint64
        run.argtypes = [ctypes.POINTER(word), word]
        run.restype = None
        for room in (0, 111, 112, 223, 224, 225, 4096):
            row = (word * 8)()
            run(row, room)
            if room < 112:
                # The wrapper BL has not been overwritten by a child BL.
                expected = [291, 112, 1, 0, 16, 16, 0, room]
            elif room < 224:
                expected = [40, 224, 1, 36, 128, 128, 0, room]
            else:
                expected = [41, 42, 0, 0, 0, 0, 1, room]
            if row[:] != expected:
                raise ValueError((room, row[:], expected))
    print("Both stack shortages and normal returns passed at seven limits")


def cases(pc, dst, trap, row, words, negative):
    state = f"(runCall {pc} {dst} main-words child-words 3872 4096 0 912 0 0 false (λ _. 0))"
    text = f"""
abbrev pub main-words : List ℕ
main-words = fetch {pc} 19

abbrev pub child-words : List ℕ
child-words = fetch {dst} 17

pub main-site : Named (thunkName [ [ 100, 114, 105, 118, 101, 114 ], [ 109, 97, 105, 110 ] ]) {pc}
main-site = certify (thunkName [ [ 100, 114, 105, 118, 101, 114 ], [ 109, 97, 105, 110 ] ]) {pc} {row} refl

pub main-ok : AcceptedCaller 40 {pc} {dst} main-words
main-ok = (refl, refl, refl, refl, refl)

pub safe : SafeTwice false 40 1
safe = (omega, omega)

pub moved : MappedCall 40 {pc} {dst} false 1 {trap}
moved = mappedCall 40 {pc} {dst} false 1 {trap} main-ok evidence-0.12
    (refl, refl) evidence-0.11 omega omega refl omega omega refl omega omega

pub answer : {state}.acc ≡ 42
answer = refl

pub intermediate : {state}.arg ≡ 41
intermediate = refl

pub returned : {state}.pc ≡ 912
returned = refl

pub guard : (run 5 child-words 3872
    (cpu 0 3984 4080 {pc + 52} 41 41 true (λ _. 0))).pc ≡ 24
guard = refl
"""
    if negative:
        for name, i, mask in [("frame", 2, 16384), ("literal", 7, 32), ("first", 8, 1),
                              ("normalize", 9, 1), ("slot", 10, 32768), ("argument", 11, 6),
                              ("second", 12, 1), ("link", 12, 1 << 31), ("result", 14, 32768),
                              ("restore", 17, 32), ("ret", 18, 32)]:
            changed = words.copy()
            changed[i] ^= mask
            text += f"""
pub bad-{name} : AcceptedCaller 40 {pc} {dst} {literal(changed)}
bad-{name} = (refl, refl, refl, refl, refl)
"""
        text += """
pub bad-overflow : SafeTwice false 254 1
bad-overflow = (omega, omega)

pub bad-underflow : SafeTwice true 1 1
bad-underflow = (omega, omega)
"""
    return text


def verify(exe, negative, native):
    data, binary, groups, leaves, _ = inputs(exe, ["mylib::next"])
    image = Image(exe)
    pc, trap, ins = image.trap("driver::main.thunk")
    dst = image.address("mylib::next.thunk")
    addr, row = symbols(binary)["driver::main.thunk"]
    if addr != pc or leaves[0]["pc"] != dst or ins != 0xd4200000:
        raise ValueError("symbol or trap mismatch")
    words = [image.text[pc + 4*i] for i in range(19)]
    leaf = [image.text[dst + 4*i] for i in range(17)]
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        src = stage(root, data, binary, groups, leaves)
        project = root/"antt-project.json"
        config = json.loads(project.read_text())
        config["mounts"]["ValidateTwo"] = str(HERE)
        project.write_text(json.dumps(config))
        shutil.copyfile(HERE/"FetchTwo.antt", src/"FetchTwo.antt")
        shutil.copyfile(LEAF/"FetchSlide.antt", src/"FetchSlide.antt")
        lib = src/"Lib.antt"
        source = lib.read_text().replace("pub mod Bridge", """pub mod Bridge
pub mod FetchSlide
pub mod FetchTwo
from Prim.Native.Nat use ℕ
from std.List use List
from Validate.Bridge use fetch
from ValidateLeaf use cpu, run
from ValidateTwo use AcceptedCaller, SafeTwice, runCall
from Validate.FetchTwo use MappedCall, mappedCall""")
        source += cases(pc, dst, trap, row, words, negative)
        lib.write_text(source)
        expected = set(re.findall(r"^pub (bad-[a-z-]+) :", source, re.M))
        result = subprocess.run([os.environ.get("ANTT", "antt"), "check", "--no-cache", "-j", "1",
                                 "--no-advice", "src/Lib.antt"], cwd=root,
                                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        seen = set(re.findall(r"in `(bad-[a-z-]+)`", result.stdout))
        if (result.returncode != int(bool(expected)) or seen != expected or "not accepted:" in result.stdout
                or "DependsOnUnadmitted" in result.stdout
                or f"{len(expected)} rejected, 0 with holes" not in result.stdout):
            raise RuntimeError(result.stdout)
        print(result.stdout.splitlines()[-1].split(";")[0])
    if exe.read_bytes() != binary:
        raise ValueError("fixture changed during validation")
    if native:
        if subprocess.run([exe]).returncode != 42:
            raise ValueError("signed fixture did not return 42")
        replay(pc, dst, trap, words, leaf)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--negative", action="store_true")
    parser.add_argument("--native", action="store_true")
    args = parser.parse_args()
    verify(args.executable.resolve(strict=True), args.negative, args.native)
