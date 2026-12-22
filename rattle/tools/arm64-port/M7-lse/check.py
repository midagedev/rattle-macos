#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare native ARM64 LSE instructions with bit, comparison and exchange semantics."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = (HERE/"src/Lib.antt").read_text()
OPS = ("ldclr", "ldeor", "ldset", "ldsmax", "ldsmin", "ldumax", "ldumin", "swp")


def native(root):
    asm, names, decls = [".text"], [], []
    for op in OPS:
        for size, suffix in enumerate(("b", "h", "", "")):
            reg = "x" if size == 3 else "w"
            for mode in ("", "l", "a", "al"):
                name = f"op{len(names)}"
                names.append(name)
                decls.append(f"extern uint64_t {name}(uint64_t *, uint64_t);")
                asm.extend([f".globl _{name}", f"_{name}:", "mov x2, #-1",
                            f"{op}{mode}{suffix} {reg}1, {reg}2, [x0]", "mov x0, x2", "ret"])
    (root/"cases.h").write_text("\n".join(decls) + "\nstatic const Operation cases[] = {" +
                                ", ".join(names) + "};\n")
    (root/"probe.S").write_text("\n".join(asm)+"\n")
    exe = root/"probe"
    subprocess.run(["clang", "-arch", "arm64", "-march=armv8.1-a+lse", "-O2",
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
    source = ""
    for i, name in enumerate(names):
        pc = pcs["_"+name]
        op, size, acquire, release = i//16+1, i//4%4, i//2%2, i%2
        source += f"""
pub {name} : ({text[pc]} + 0 ≡ 0x92800002) ×
    ({text[pc+4]} + 0 ≡ word {op} {size} {acquire} {release} 1 2 0) ×
    ({text[pc+8]} + 0 ≡ 0xaa0203e0) × ({text[pc+12]} + 0 ≡ 0xd65f03c0)
{name} = (refl, refl, refl, refl)
"""
        n = 1 << size
        bits = n * 8
        source += f"""
pub linked{i} : (m : Bytes) (a x : ℕ) → Valid m →
    let out = execute m a x {text[pc+4]} in
    (out.old ≡ load {n} m a) ×
    (load {n} out.mem a ≡ change {op} {bits} out.old (x % (2 ^ {bits})))
linked{i} m a x valid =
    let trace = effect m a {n} {bits} {op} x valid omega omega refl omega in
    (trace.0, trace.2)
"""
    check(root, SOURCE + source)
    subprocess.run([exe], check=True, timeout=60)
    print("128 linked LSE functions, 2106752 comparisons, 20000 exchanges passed")
    return source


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
        bad = {}
        for label, theorem, good, wrong in [
            ("source", "decode", "65536 % 32", "65536 % 16"),
            ("mode", "decode", "8388608 % 2", "4194304 % 2"),
            ("signed", "compare", "(ltb y half)\ncompare", "(ltb x half)\ncompare"),
            ("clr", "logic", "not (test_bit y i)", "test_bit y i"),
            ("eor", "logic", "not (beq", "(beq"),
            ("set", "logic", "|| test_bit", "&& test_bit"),
            ("max", "opposite", "change 4", "change 6"),
            ("min", "opposite", "change 5", "change 7"),
            ("old", "effect", "out.old ≡ load bytes m a", "out.old ≡ rs"),
            ("outside", "effect", "a + bytes ≤ i", "a + bytes ≤ i + 1"),
            ("swap", "exchange", "second.old ≡ x", "second.old ≡ y"),
        ]:
            block = SOURCE[SOURCE.index("pub " + theorem + " :"):].split("\n\n")[0]
            if good not in block:
                raise ValueError(good)
            name = "bad-" + label
            bad[name] = block.replace(good, wrong).replace(theorem, name)
        for label, i, mask in [("acquire", 2, 1 << 23), ("release", 3, 1 << 22),
                               ("rs", 17, 1 << 16), ("rt", 41, 1), ("base", 88, 32)]:
            block = linked[linked.index(f"pub op{i} :"):].split("\n\n")[0]
            name = "bad-" + label
            actual = re.findall(r"\((\d+) [+] 0", block)[1]
            bad[name] = block.replace(actual, str(int(actual)^mask)).replace(f"op{i}", name)
        for label, i, mask in [("width", 127, 1 << 30), ("operation", 64, 1 << 13)]:
            block = linked[linked.index(f"pub linked{i} :"):].split("\n\n")[0]
            name = "bad-" + label
            actual, = re.findall(r"execute m a x (\d+)", block)
            bad[name] = block.replace(actual, str(int(actual)^mask)).replace(f"linked{i}", name)
        check(root, SOURCE + "\n".join(bad.values()), bad)


if __name__ == "__main__":
    main()
