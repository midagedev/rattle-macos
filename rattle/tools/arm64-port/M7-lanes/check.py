#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare native ARM64 SIMD instructions with two-lane semantics."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = (HERE/"src/Lib.antt").read_text()

# Assembly, encoder expression, changed architectural observations, mutant mask.
CASES = [
    ("orr v0.16b,v0.16b,v1.16b", "orr 0 0 1", {0: "bit_or (s.v 0 0) (s.v 1 0)", 1: "bit_or (s.v 0 1) (s.v 1 1)"}, 65536),
    ("orr v31.16b,v0.16b,v1.16b", "orr 31 0 1", {4: "bit_or (s.v 0 0) (s.v 1 0)", 5: "bit_or (s.v 0 1) (s.v 1 1)"}, 32),
    ("movi v0.2d,#0", "0x6f00e400 + 0", {0: "0", 1: "0"}, 1),
    ("movi v31.2d,#0", "0x6f00e400 + 31", {4: "0", 5: "0"}, 31),
    ("ins v0.d[0],x1", "transfer 0 0 0 1", {0: "s.x 1"}, 1048576),
    ("ins v0.d[1],x1", "transfer 0 1 0 1", {1: "s.x 1"}, 1048576),
    ("fmov v0.d[1],x1", "high 1 0 1", {1: "s.x 1"}, 65536),
    ("umov x1,v0.d[0]", "transfer 1 0 1 0", {6: "s.v 0 0"}, 8192),
    ("umov x1,v0.d[1]", "transfer 1 1 1 0", {6: "s.v 0 1"}, 1048576),
    ("fmov x1,v0.d[1]", "high 0 1 0", {6: "s.v 0 1"}, 65536),
    ("ins v31.d[1],xzr", "transfer 0 1 31 31", {5: "0"}, 32),
    ("umov x1,v31.d[1]", "transfer 1 1 1 31", {6: "s.v 31 1"}, 1),
    ("umov xzr,v31.d[0]", "transfer 1 0 31 31", {}, 30),
    ("fmov xzr,v31.d[1]", "high 0 31 31", {}, 30),
    ("fmov v31.d[1],xzr", "high 1 31 31", {5: "0"}, 32),
    ("orr v0.16b,v31.16b,v31.16b", "orr 0 31 31",
     {i: f"bit_or (s.v 31 {i}) (s.v 31 {i})" for i in range(2)}, 65536),
]


def native(root):
    asm, names, decls = [".text"], [], []
    for i, (ins, _, _, _) in enumerate(CASES):
        name = f"op{i}"
        names.append(name)
        decls.append(f"extern void {name}(uint64_t *);")
        asm.extend([f".globl _{name}", f"_{name}:", "ldp q0,q1,[x0]", "ldr q31,[x0,#32]",
                    "ldr x1,[x0,#48]", ins, "stp q0,q1,[x0]", "str q31,[x0,#32]",
                    "str x1,[x0,#48]", "ret"])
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
    subprocess.run([exe], check=True)
    return [text[pcs["_"+name] + 12] for name in names]


def observation(name, word, changes):
    fields = [f"v {r} {lane}" for r in (0, 1, 31) for lane in (0, 1)] + ["x 1"]
    props = [f"(t.{field} ≡ {changes.get(i, 's.'+field)})" for i, field in enumerate(fields)]
    return (f"pub {name} : (s : State) → let t = execute s {word} in\n    " +
            " ×\n    ".join(props) + f"\n{name} s = (" + ", ".join(["refl"]*len(fields)) + ")\n")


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
        for i, word in enumerate(linked):
            _, encoding, changes, mask = CASES[i]
            good.append(f"pub enc{i} : {word} + 0 ≡ {encoding}\nenc{i} = refl\n")
            good.append(observation(f"linked{i}", word, changes))
            # Change legal fields. Reject via semantics alone, without a word equality.
            name = f"bad-{i}"
            bad[name] = observation(name, word ^ mask, changes)
        check(root, SOURCE + "\n".join(good))
        check(root, SOURCE + "\n".join(bad.values()), bad)
        print(f"{len(linked)} linked instructions, {len(linked)*4096} native cases passed")


if __name__ == "__main__":
    main()
