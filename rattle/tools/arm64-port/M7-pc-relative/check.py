#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check ADR/ADRP with AnTT and the Apple assembler. Optionally inspect a linked Rattle probe."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = (HERE/"src/Lib.antt").read_text()


def text(path):
    words = {}
    for row in subprocess.check_output(["otool", "-t", path], text=True).splitlines():
        fields = row.split()
        if fields and re.fullmatch("[a-f0-9]{16}", fields[0]):
            for i, word in enumerate(fields[1:]):
                words[int(fields[0], 16)+4*i] = int(word, 16)
    return words


def apple(root):
    lines, expected = [".text"], []
    for page in (False, True):
        for rd in (0, 1, 16, 30, 31):
            for delta in (-1048576, -1048575, -1048574, -1048573, -5, -4, -3, -2, -1,
                          0, 1, 2, 3, 4, 1048572, 1048573, 1048574, 1048575):
                op = "adrp" if page else "adr"
                reg = "xzr" if rd == 31 else f"x{rd}"
                lines.append(f"{op} {reg}, #{delta * (4096 if page else 1)}")
                hi, lo = divmod(delta % (1 << 21), 4)
                expected.append((0x90000000 if page else 0x10000000) + (lo << 29) + (hi << 5) + rd)
    obj = root/"apple.o"
    subprocess.run(["clang", "-arch", "arm64", "-x", "assembler", "-c", "-", "-o", obj],
                   input="\n".join(lines)+"\n", text=True, check=True)
    if text(obj) != {4*i: w for i, w in enumerate(expected)}:
        raise ValueError("Apple assembly mismatch")
    print(f"{len(expected)} Apple assembler words matched")


def linked(path, bad):
    names, words = {}, text(path)
    for line in subprocess.check_output(["nm", "-n", path], text=True).splitlines():
        fields = line.split()
        if len(fields) == 3 and re.fullmatch("[a-f0-9]{16}", fields[0]):
            names[fields[2]] = int(fields[0], 16)
    # ADR X8,#8; B _enter; STP FP,LR. Use the continuation, not a target
    # inferred by decoding the instruction under test.
    entry = names["_enter"]
    pc = next(addr+112 for label, addr in names.items() if label.endswith("::adapter")
              and words.get(addr+120) == 0xa9bf7bfd and words.get(addr+112, 0) & 31 == 8)
    branch = words[pc+4]
    claims = [f"({words[pc]} + 0 ≡ encode 0 8 (field {pc} {pc+8}))",
              f"(address {pc} {words[pc]} ≡ {pc+8})",
              f"({branch} / 33554432 ≡ 10)",
              f"({pc+4} + 4 * ({branch} % 67108864) ≡ {entry})"]
    print(f"ADR X8 at {pc:#x} to adapter continuation {pc+8:#x}")
    for label, site, reg in [("_thread_key", entry + 44, 0),
                             ("__mh_execute_header", names["_main"] + 140, 9)]:
        target = names[label]
        w, add = words[site], words[site+4]
        claims.extend([f"(accepts ({site} / 4096) ({target} / 4096) ≡ true)",
                       f"({w} + 0 ≡ encode 1 {reg} (field ({site} / 4096) ({target} / 4096)))",
                       f"({add} + 0 ≡ 0x91000000 + ({target} % 4096) * 1024 + {reg} * 33)",
                       f"(adrpValue {site} {w} + ({add} / 1024 % 4096) ≡ {target})"])
        print(f"ADRP/ADD X{reg} at {site:#x} to {label} {target:#x}")
    for name, index, mask in (("adr", 0, 1 << 29), ("page", 5, 1 << 5),
                              ("offset", 6, 1 << 10), ("sign", 9, 1 << 23)):
        key = "bad-linked-" + name
        changed = re.sub(r"^\((\d+)", lambda m: "(" + str(int(m[1]) ^ mask), claims[index])
        if changed == claims[index]:
            raise ValueError("mutation missed linked word")
        bad[key] = f"pub {key} : {changed}\n{key} = refl\n"
    return "\npub linked : " + " ×\n    ".join(claims) + "\nlinked = (" + ", ".join(["refl"]*len(claims)) + ")\n"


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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--linked", type=Path, help="linked native Rattle executable")
    args = parser.parse_args()
    project = json.loads((HERE/"antt-project.json").read_text())
    for key, path in project["mounts"].items():
        project["mounts"][key] = str((HERE/path).resolve())
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"src").mkdir()
        (root/"antt-project.json").write_text(json.dumps(project))
        apple(root)
        bad = {}
        extra = linked(args.linked, bad) if args.linked else ""
        check(root, SOURCE + extra)
        for label, theorem, old, new in [
            ("low", "decode", "imm % 4", "imm % 2"),
            ("high", "decode", "imm / 4", "imm / 8"),
            ("rd", "decode", "w % 32 ≡ rd", "w % 32 ≡ 0"),
            ("class", "decode", "≡ page", "≡ 1"),
            ("positive", "signed", "dest < pc", "dest ≤ pc"),
            ("negative", "tooLow", "1048576 < pc", "1048576 ≤ pc"),
            ("scale", "pageTarget", "dest / 4096 * 4096", "dest / 4096 * 16384"),
            ("add", "pageTarget", "+ dest % 4096", "+ dest % 4095"),
            ("back", "backward", "2097152 - delta", "2097151 - delta"),
            ("boundary", "boundaries", "4095 / 4096", "4096 / 4096"),
        ]:
            block = SOURCE[SOURCE.index(f"pub {theorem} :"):].split("\n\n")[0]
            if old not in block:
                raise ValueError(old)
            key = "bad-" + label
            bad[key] = block.replace(old, new).replace(theorem, key)
        check(root, SOURCE + "\n".join(bad.values()), bad)


if __name__ == "__main__":
    main()
