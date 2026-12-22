#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare native ARM64 FCMP, FCMPE and FCSEL with NZCV and IEEE bit-pattern rules."""
import json
import os
from pathlib import Path
import re
import math
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = (HERE/"src/Lib.antt").read_text()
CONDS = "eq ne hs lo mi pl vs vc hi ls ge lt gt le al nv".split()


def cases():
    for size, r in enumerate("sd"):
        for mode, op in enumerate(("fcmp", "fcmp", "fcmpe", "fcmpe")):
            rhs = "#0.0" if mode % 2 else r + "2"
            yield size, mode, f"{op} {r}1,{rhs}", f"cmp {size} 1 2 {mode//2} {mode%2}"
        for c, name in enumerate(CONDS):
            yield size, c + 4, f"fcsel {r}0,{r}1,{r}2,{name}", f"sel {size} 0 1 2 {c}"


def native(root):
    asm, names, decls = [".text"], [], []
    setup = ["mrs x8,fpcr", "mrs x9,fpsr", "msr fpcr,xzr", "msr fpsr,xzr",
             "ldr d1,[x0,#8]", "ldr d2,[x0,#16]", "ldr x10,[x0,#24]",
             "msr nzcv,x10", "movi v0.16b,#255"]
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


def patterns(size):
    sign = 1 << (63 if size else 31)
    inf = 0x7ff0000000000000 if size else 0x7f800000
    quiet = 1 << (51 if size else 22)
    for x in [0, 1, 2*quiet-1, 2*quiet, inf//2, inf-1, inf, inf+1, inf+quiet+17]:
        yield x
        yield x | sign


def compare(size, mode, x, y):
    inf = 0x7ff0000000000000 if size else 0x7f800000
    fmt = "<d" if size else "<f"
    a, b = (struct.unpack(fmt, v.to_bytes(4 << size, "little"))[0] for v in (x, y))
    if mode % 2:
        b, y = 0.0, 0
    if math.isnan(a) or math.isnan(b):
        quiet = 1 << (51 if size else 22)
        invalid = mode >= 2 or any(inf < (v & (inf | (2*quiet-1))) < inf+quiet for v in (x, y))
        return 3, invalid
    return (8 if a < b else 6 if a == b else 2), False


def first(c, flags):
    n, z, carry, v = (bool(flags & bit) for bit in (8, 4, 2, 1))
    return (z, not z, carry, not carry, n, not n, v, not v,
            carry and not z, not carry or z, n == v, n != v,
            not z and n == v, z or n != v, True, True)[c]


def exercise(exe):
    requests, expected = bytearray(), []
    mask = (1 << 64) - 1
    for i, (size, mode, _, _) in enumerate(cases()):
        for x in patterns(size):
            for y in patterns(size):
                for f in ([15] if mode < 4 else range(16)):
                    requests.extend(struct.pack("<8Q", i, x, y, f << 28, 0, 0, 0, 0))
                    if mode < 4:
                        flags, status = compare(size, mode, x, y)
                        expected.append((mask, mask, flags << 28, int(status)))
                    else:
                        expected.append((x if first(mode-4, f) else y, 0, f << 28, 0))
    data = subprocess.check_output([exe], input=requests)
    if len(data) != len(expected)*32:
        raise ValueError("truncated result")
    for k, (got, want) in enumerate(zip(struct.iter_unpack("<4Q", data), expected)):
        if got != want:
            row = struct.unpack_from("<4Q", requests, k*64)
            raise ValueError((row, got, want))
    print(f"{len(expected)} native result, NZCV and FPSR checks passed")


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
        for i, (size, mode, _, encoding) in enumerate(cases()):
            w = linked[i]
            good.append(f"pub enc{i} : {w} + 0 ≡ {encoding}\nenc{i} = refl\n")
            if mode < 4:
                for a, x in enumerate(patterns(size)):
                    for b, y in enumerate(patterns(size)):
                        flags, invalid = compare(size, mode, x, y)
                        name = f"cmp{i}-{a}-{b}"
                        claim = (f"pub {name} : runCmp {w} {x} {y} ≡ "
                                 f"({flags}, {str(invalid).lower()})\n{name} = refl\n")
                        good.append(claim)
                        if (a, b) in ((16, 0), (0, 2)):
                            mask = 16 if a else 8
                            key = f"bad-{i}-{mask}"
                            bad[key] = claim.replace(name, key).replace(f"runCmp {w} ", f"runCmp {w^mask} ")
            else:
                for f in range(16):
                    name = f"select{i}-{f}"
                    arg = "x" if first(mode-4, f) else "y"
                    claim = (f"pub {name} : (x y : ℕ) → choose {w} {f} x y ≡ {arg}\n"
                             f"{name} x y = refl\n")
                    good.append(claim)
                    # AL and NV are both unconditional. Change these to EQ.
                    if f == 0:
                        key = f"bad-{i}"
                        other = w & ~0xf000 if mode >= 18 else w ^ 4096
                        bad[key] = claim.replace(name, key).replace(f"choose {w} ", f"choose {other} ")
        check(root, SOURCE + "\n".join(good))
        check(root, SOURCE + "\n".join(bad.values()), bad)


if __name__ == "__main__":
    main()
