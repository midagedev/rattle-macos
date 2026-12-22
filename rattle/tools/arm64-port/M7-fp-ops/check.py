#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare native ARM64 unary and fused operations against exact integer arithmetic."""
import json
import os
from pathlib import Path
import re
from ieee import Format
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = (HERE/"src/Lib.antt").read_text()


def cases():
    unary = {0:"fmov", 1:"fabs", 2:"fneg", 3:"fsqrt", 8:"frintn", 9:"frintp",
             10:"frintm", 11:"frintz", 12:"frinta", 14:"frintx", 15:"frinti"}
    for size, r in enumerate("sd"):
        for op, name in unary.items():
            yield size, op, f"{name} {r}0,{r}1", f"unary {size} {op} 0 1"
        yield size, 5-size, f"fcvt {'ds'[size]}0,{r}1", f"unary {size} {5-size} 0 1"
        for k, name in enumerate(("fmadd", "fmsub", "fnmadd", "fnmsub")):
            yield size, k+16, f"{name} {r}0,{r}1,{r}2,{r}3", f"fused {size} {k} 0 1 2 3"


def native(root):
    asm, names, decls = [".text"], [], []
    setup = ["mrs x8,fpcr", "mrs x9,fpsr", "ldr x10,[x0,#32]", "msr fpcr,x10", "msr fpsr,xzr",
             "ldr d1,[x0,#8]", "ldr d2,[x0,#16]", "ldr d3,[x0,#24]",
             "msr nzcv,xzr", "movi v0.16b,#255"]
    for i, (_, _, ins, _) in enumerate(cases()):
        name = f"op{i}"
        names.append(name)
        decls.append(f"extern void {name}(uint64_t *);")
        asm.extend([f".globl _{name}", f"_{name}:", *setup, ins, "str q0,[x0,#32]",
                    "mrs x10,nzcv", "mrs x11,fpsr", "stp x10,x11,[x0,#48]",
                    "msr fpsr,x9", "msr fpcr,x8", "ret"])
    (root/"cases.h").write_text("\n".join(decls) + "\nstatic const Operation cases[] = {" +
                                ", ".join(names) + "};\n")
    (root/"probe.S").write_text("\n".join(asm)+"\n")
    exe = root/"probe"
    subprocess.run(["clang", "-arch", "arm64", "-Wall", "-Werror", "-O2",
                    "-I", root, HERE/"driver.c", root/"probe.S", "-o", exe], check=True)
    pcs, text = {}, {}
    for row in subprocess.check_output(["nm", "-n", exe], text=True).splitlines():
        fields = row.split()
        if len(fields) == 3 and fields[1] in ("t", "T"):
            pcs[fields[2]] = int(fields[0], 16)
    for row in subprocess.check_output(["otool", "-t", exe], text=True).splitlines():
        fields = row.split()
        if fields and re.fullmatch("[a-f0-9]{16}", fields[0]):
            for i, word in enumerate(fields[1:]):
                text[int(fields[0], 16)+4*i] = int(word, 16)
    return exe, [text[pcs["_"+name] + len(setup)*4] for name in names]


def exercise(exe):
    requests, expected = bytearray(), []
    for i, (size, op, _, _) in enumerate(cases()):
        fmt = Format(size)
        for rounding in range(4):
            inputs = fmt.triples() if op >= 16 else ((x, 0, 0) for x in fmt.samples())
            for x, y, a in inputs:
                requests.extend(struct.pack("<8Q", i, x, y, a, rounding << 22, 0, 0, 0))
                value, status = (fmt.fused(op-16, x, y, a, rounding) if op >= 16
                                 else fmt.unary(op, x, rounding))
                expected.append((value, 0, 0, status))
    data = subprocess.check_output([exe], input=requests)
    if len(data) != len(expected)*32:
        raise ValueError("truncated result")
    for k, (got, want) in enumerate(zip(struct.iter_unpack("<4Q", data), expected)):
        if got != want:
            row = struct.unpack_from("<5Q", requests, k*64)
            raise ValueError((list(cases())[row[0]], list(map(hex, row)), list(map(hex, got)), list(map(hex, want))))
    print(f"{len(expected)} native Q, NZCV and FPSR checks passed")


def check(directory, source, rejected=()):
    (directory/"src/Lib.antt").write_text(source)
    run = subprocess.run([os.environ.get("ANTT", "antt"), "check", "-j", "1",
                          "--no-cache", "--no-advice", "src/Lib.antt"],
                         cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True)
    names = set(re.findall(r"in `(bad-[a-zA-Z0-9_-]+)`", run.stdout))
    if (run.returncode != int(bool(rejected)) or names != set(rejected)
            or f"{len(rejected)} rejected, 0 with holes" not in run.stdout):
        raise RuntimeError(run.stdout)
    print(run.stdout.splitlines()[-1].split(";")[0])


def main():
    project = json.loads((HERE/"antt-project.json").read_text())
    for key, path in project["mounts"].items():
        project["mounts"][key] = str((HERE/path).resolve())
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"src").mkdir()
        (root/"antt-project.json").write_text(json.dumps(project))
        exe, linked = native(root)
        exercise(exe)
        good, bad = [], {}
        for i, (size, op, _, encoding) in enumerate(cases()):
            w = linked[i]
            good.append(f"pub enc{i} : {w} + 0 ≡ {encoding}\nenc{i} = refl\n")
            good.append(claim(f"case{i}", w, size, op))
            if op >= 16:
                # Change each sign control and each register independently.
                masks = [1 << b for b in (15, 21, 5, 16, 10)]
            else:
                other = {4:3, 5:3, 12:11}.get(op, op ^ 1)
                masks = [(op ^ other) << 15, 32]
            for mask in masks:
                key = f"bad-{i}-{mask}"
                bad[key] = claim(key, w ^ mask, size, op)
        check(root, SOURCE + "\n".join(good))
        check(root, SOURCE + "\n".join(bad.values()), bad)


def claim(name, word, size, op):
    sign = 1 << (63 if size else 31)
    if op < 16:
        form = "fromOne"
        arity = 4
        result = {
            0: "regs 1", 1: f"regs 1 % {sign}", 2: f"flip {sign} (regs 1)",
            3: f"f {size} 0 mode (regs 1)", 4: f"f {size} 1 mode (regs 1)",
            5: f"f {size} 1 mode (regs 1)", 14: f"f {size} 3 mode (regs 1)",
            15: f"f {size} 2 mode (regs 1)",
        }.get(op, f"f {size} 2 {op-8} (regs 1)")
    else:
        form = "fromThree"
        arity = 5
        x = f"flip {sign} (regs 1)" if op in (17, 18) else "regs 1"
        a = f"flip {sign} (regs 3)" if op in (18, 19) else "regs 3"
        result = f"f {size} mode ({x}) (regs 2) ({a})"
    return (f"pub {name} : (f : {'ℕ → '*arity}ℕ) (mode : ℕ) (regs : ℕ → ℕ) →\n"
            f"    {form} f {word} mode regs ≡ {result}\n{name} f mode regs = refl\n")


if __name__ == "__main__":
    main()
