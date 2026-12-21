#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check exclusive instruction fields and native retry and CLREX paths."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = (HERE/"src/Lib.antt").read_text()


def native(root):
    lines, declarations = [".text"], []
    for i in range(16):
        size, order = divmod(i, 4)
        suffix = ("b", "h", "", "")[size]
        data = "x1" if size == 3 else "w1"
        ld = ("ldaxr" if order & 1 else "ldxr") + suffix
        st = ("stlxr" if order & 2 else "stxr") + suffix
        for case in ("increment", "cancel"):
            name = f"{case}{i}"
            declarations.append(f"extern uint64_t {name}(uint64_t *);")
            lines.extend([f".globl _{name}", f"_{name}:", f"{ld} {data}, [x0]",
                          "clrex" if case == "cancel" else "mov x3, x1",
                          "add x1, x1, #1", f"{st} w2, {data}, [x0]"])
            if case == "increment":
                lines.extend([f"cbnz w2, _{name}", "mov x0, x3"])
            else:
                lines.append("mov w0, w2")
            lines.append("ret")
    for case in ("increment", "cancel"):
        table = ", ".join(f"{case}{i}" for i in range(16))
        declarations.append(f"static uint64_t (*const {case}[])(uint64_t *) = {{{table}}};")
    (root/"cases.h").write_text("\n".join(declarations)+"\n")
    (root/"probe.S").write_text("\n".join(lines)+"\n")
    exe = root/"probe"
    subprocess.run(["clang", "-O2", "-arch", "arm64", "-I", root, HERE/"driver.c",
                    root/"probe.S", "-o", exe], check=True)
    subprocess.run([exe], check=True, timeout=45)
    print("16 CLREX and wrapping loops, four workers, 640000 total shared increments passed")
    names, words = {}, {}
    for row in subprocess.check_output(["nm", "-n", exe], text=True).splitlines():
        fields = row.split()
        if len(fields) == 3 and fields[1] in ("t", "T"):
            names[fields[2]] = int(fields[0], 16)
    for row in subprocess.check_output(["otool", "-t", exe], text=True).splitlines():
        fields = row.split()
        if fields and re.fullmatch("[a-f0-9]{16}", fields[0]):
            for i, word in enumerate(fields[1:]):
                words[int(fields[0], 16)+4*i] = int(word, 16)
    source = ""
    for i in range(16):
        size, order = divmod(i, 4)
        for name, guards in [
            (f"increment{i}", (0xaa0103e3, 0x35ffff82, 0xaa0303e0, 0xd65f03c0)),
            (f"cancel{i}", (0xd5033f5f, 0x2a0203e0, 0xd65f03c0)),
        ]:
            pc = names["_"+name]
            expected = [f"word {size} 1 {order&1} 31 1 0", guards[0], 0x91000421,
                        f"word {size} 0 {order>>1} 2 1 0", *guards[1:]]
            claims = [f"({words[pc+4*j]} + 0 ≡ {wanted})" for j, wanted in enumerate(expected)]
            source += f"\npub {name} : " + " × ".join(claims) + "\n"
            source += f"{name} = (" + ", ".join(["refl"]*len(claims)) + ")\n"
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
        check(root, SOURCE + linked)
        bad = {}
        for label, theorem, old, replacement in [
            ("order", "decode", "32768 % 2", "16384 % 2"),
            ("status", "decode", "65536 % 32", "65536 % 16"),
            ("cleared", "cleared", "attempt (clear t)", "attempt t"),
            ("equal", "interference", "t.epoch < now", "t.epoch ≤ now"),
            ("spurious", "spurious", "now false next", "now true next"),
            ("increment", "success", "out.generation ≡ now + 1", "out.generation ≡ now"),
            ("spill", "success", "a + n ≤ k", "a + n ≤ k + 1"),
            ("stable", "committed", "seen ≡ now → load", "seen < now → load"),
            ("lost", "compete", "lost.status ≡ 1", "lost.status ≡ 0"),
            ("retry", "compete", "fresh.value + 1) in", "first.value + 1) in"),
            ("mask", "increment", "x + 1) % 256", "x + 1) % 255"),
        ]:
            block = SOURCE[SOURCE.index("pub " + theorem + " :"):].split("\n\n")[0]
            if old not in block:
                raise ValueError(old)
            name = "bad-" + label
            bad[name] = block.replace(old, replacement).replace(theorem, name)
        for label, case, index, mask in [
            ("acquire", "increment15", 0, 1 << 15),
            ("release", "increment15", 3, 1 << 15),
            ("retryPC", "increment0", 4, 32),
            ("clear", "cancel0", 1, 1 << 8),
            ("storeReg", "cancel0", 3, 1 << 16),
        ]:
            name = "bad-" + label
            block = linked[linked.index(f"pub {case} :"):].split("\n\n")[0]
            encoded = re.findall(r"\((\d+) [+] 0", block)[index]
            bad[name] = block.replace(encoded, str(int(encoded)^mask), 1).replace(case, name)
        check(root, SOURCE + "\n".join(bad.values()), bad)


if __name__ == "__main__":
    main()
