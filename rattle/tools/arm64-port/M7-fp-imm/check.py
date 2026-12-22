#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare native ARM64 scalar immediate instructions with exact IEEE encodings."""
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = (HERE/"src/Lib.antt").read_text()


def native(root):
    asm = [".text", ".globl _probe", "_probe:"]
    expected = []
    for reg, fmt in (("s", "<f"), ("d", "<d")):
        for i in range(256):
            # Numerator in 16..31, signed exponent in -3..4.
            exp = (i // 16 + 4) % 8 - 3
            value = (-1 if i >= 128 else 1) * (16 + i % 16) * 2.0**(exp - 4)
            expected.append(int.from_bytes(struct.pack(fmt, value), "little"))
            asm.extend(["movi v0.16b,#255", f"fmov {reg}0,#{value}", "str q0,[x0],#16"])
    asm.append("ret")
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
    observed = list(struct.iter_unpack("<QQ", subprocess.check_output([exe])))
    if observed != [(bits, 0) for bits in expected]:
        raise RuntimeError("FMOV result or upper lane mismatch")
    return [(text[pcs["_probe"] + j*12 + 4], val) for j, val in enumerate(expected)]


def claim(name, j, actual, value, negative=False):
    expand = "expandS" if j < 256 else "expandD"
    result = f"{expand} ({actual} / 8192 % 256) ≡ {value}"
    if negative:
        return f"pub {name} : {result}\n{name} = refl\n"
    return (f"pub {name} : ({actual} + 0 ≡ word {j // 256} 0 {j % 256}) × ({result})\n"
            f"{name} = (refl, refl)\n")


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
        linked = native(root)
        good, bad = [], {}
        for j, (actual, value) in enumerate(linked):
            good.append(claim(f"case{j}", j, actual, value))
        for width in range(2):
            for bit in range(8):
                j = width*256 + 63
                actual, value = linked[j]
                name = f"bad-{width}-{bit}"
                bad[name] = claim(name, j, actual ^ (8192 << bit), value, True)
        source = SOURCE.replace("use ◌≡◌", "use refl, ◌≡◌")
        check(root, source + "\n".join(good))
        check(root, source + "\n".join(bad.values()), bad)
        print(f"{len(linked)} linked FMOV encodings and native Q results passed")


if __name__ == "__main__":
    main()
