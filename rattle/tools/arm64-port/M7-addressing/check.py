#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check indexed addressing, data transfer and writeback in native ARM64 functions."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = (HERE/"src/Lib.antt").read_text()


def accesses():
    for op in (0, 1):
        for size, (suffix, reg) in enumerate((("b", "w"), ("h", "w"), ("", "w"), ("", "x"))):
            yield ("str" if op == 0 else "ldr") + suffix, reg, size, 256*size+op, 0, 1-op, 0
    for op in (2, 3):
        for size, suffix in enumerate(("b", "h", "w")[:5-op]):
            yield "ldrs"+suffix, "x" if op == 2 else "w", size, 256*size+op, 64 if op == 2 else 32, 0, 0
    for op in (0, 1):
        for size, reg in enumerate("bhsdq"):
            tag = 16 + op + (2 if size == 4 else 256*size)
            yield "str" if op == 0 else "ldr", reg, size, tag, 0, 1-op, 1


def forms(size):
    # Assembly operand, index value, access and writeback deltas, AnTT term.
    for d in (-256, -1, 0, 255):
        yield f"[x0], #{d}", 0, 0, d, f"nine TAG 1 0 3 {d%512}"
        yield f"[x0, #{d}]!", 0, d, d, f"nine TAG 3 0 3 {d%512}"
    yield "[x0, #-256]", 0, -256, 0, "nine TAG 0 0 3 256"
    yield f"[x0, #{4095<<size}]", 0, 4095<<size, 0, "scaled TAG 0 3 4095"
    for ext, index, value in [(2, "w1, uxtw", 3), (3, "x1", -3),
                              (6, "w1, sxtw", -3), (7, "x1, sxtx", -3)]:
        raw = value % (1 << 64)
        if ext in (2, 6):
            raw = 0x1234567800000000 | (value & 0xffffffff)
        for shift in (0, 1):
            suffix = (", lsl" if ext == 3 else "") + f" #{size}" if shift else ""
            yield (f"[x0, {index}{suffix}]", raw, value << (shift*size), 0,
                   f"indexed TAG 0 3 1 {ext} {shift}")


def run(root):
    decl, rows, terms, asm = [], [], [], [".text"]
    for op, reg, size, tag, sign, store, vector in accesses():
        for arg, index, offset, update, term in forms(size):
            name = f"case{len(terms)}"
            terms.append(term.replace("TAG", str(tag)))
            decl.append(f"extern void {name}(uint8_t *, uint64_t, Output *);")
            rows.append(f"{{{name}, {index}ULL, {offset}, {update}, {1<<size}, {sign}, {store}, {vector}}},")
            asm.extend([f".globl _{name}", f"_{name}:", "ldr q3, [x2]" if vector else "ldr x3, [x2]",
                        f"{op} {reg}3, {arg}", "str x0, [x2, #16]",
                        "str q3, [x2]" if vector else "stp x3, xzr, [x2]", "ret"])
    asm.extend([".globl _stack_pair", "_stack_pair:", "mov x9, sp",
                "str xzr, [sp, #-16]!", "ldr x0, [sp, xzr]", "ldr xzr, [sp], #16",
                "cmp sp, x9", "cset x1, ne", "orr x0, x0, x1", "ret"])
    (root/"cases.h").write_text("\n".join(decl + ["static const Test tests[] = {"] + rows + ["};"]))
    (root/"probe.S").write_text("\n".join(asm)+"\n")
    exe = root/"probe"
    subprocess.run(["clang", "-arch", "arm64", "-O2", "-I", root, HERE/"driver.c",
                    root/"probe.S", "-o", exe], check=True)
    names, text = {}, {}
    for row in subprocess.check_output(["nm", "-n", exe], text=True).splitlines():
        fields = row.split()
        if len(fields) == 3 and fields[2].startswith(("_case", "_stack_pair")):
            names[fields[2]] = int(fields[0], 16)
    for row in subprocess.check_output(["otool", "-t", exe], text=True).splitlines():
        fields = row.split()
        if fields and re.fullmatch("[a-f0-9]{16}", fields[0]):
            for i, word in enumerate(fields[1:]):
                text[int(fields[0], 16)+4*i] = int(word, 16)
    claims = []
    for i, term in enumerate(terms):
        w = text[names[f"_case{i}"]+4]
        claims.append(f"({w} + 0 ≡ {term})")
    stack = names["_stack_pair"]
    cert = f"""
pub linkedStack :
    ({text[stack+4]} + 0 ≡ nine 768 3 31 31 496) ×
    ({text[stack+8]} + 0 ≡ indexed 769 31 0 31 3 0) ×
    ({text[stack+12]} + 0 ≡ nine 769 1 31 31 16)
linkedStack = (refl, refl, refl)
"""
    for stride in (1, 2, 4, 8, 16):
        cert += f"""
pub negative{stride} : (x y n : ℕ) → 0 < n → n ≤ 2 ^ 31 →
    y % (2 ^ 32) ≡ 2 ^ 32 - n →
    (x + extend 6 y * {stride}) % (2 ^ 64) ≡
        (x + {stride} * (2 ^ 64) - n * {stride}) % (2 ^ 64)
negative{stride} x y n nonzero fits low = rw (sxtw y n nonzero fits low).0 omega

pub eligible{stride} : (offset : ℕ) → offset % {stride} ≡ 0 →
    offset < 4096 * {stride} →
    (offset / {stride} < 4096) × ((offset / {stride}) * {stride} ≡ offset)
eligible{stride} offset aligned inRange = (omega, omega)
"""

    for i in range(0, len(claims), 8):
        group = claims[i:i+8]
        cert += f"\npub linked{i} : " + " × ".join(group) + "\n"
        cert += f"linked{i} = (" + ", ".join(["refl"]*len(group)) + ")\n"
    check(root, SOURCE + cert)
    subprocess.run([exe], check=True, timeout=45)
    print(f"{len(claims)} linked words, {2*len(claims)} native transfers plus SP/ZR passed")
    return cert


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
        cert = run(root)
        bad = {}
        for label, theorem, before, after in [
            ("field", "decodeNine", "4096 % 512", "4096 % 256"),
            ("scaled", "decodeScaled", "1024 % 4096", "1024 % 2048"),
            ("option", "decodeIndex", "8192 % 8", "8192 % 4"),
            ("post", "writeback", "(x, next)", "(next, next)"),
            ("pre", "writeback", "(next, next)", "(x, next)"),
            ("plain", "writeback", "(next, x)", "(next, next)"),
            ("low", "minus", "n ≤ 256", "n ≤ 257"),
            ("high", "plus", "n < 256", "n ≤ 256"),
            ("signed", "sxtw", "extend 6 x", "extend 2 x"),
            ("shift", "regOffset", "extend ext y * bytes", "extend ext y * 1"),
            ("data", "negativeLoad", "modulus + value", "modulus + value + 1"),
            ("outside", "transfer", "a + bytes ≤ i", "a + bytes ≤ i + 1"),
            ("zero", "spZero", "asOperand regs 31", "asBase regs sp 31"),
            ("alias", "disjoint", "eqb rn rt ≡ false", "rn ≡ rt"),
            ("stack", "stackPair", "496) 16", "496) 8"),
            ("negativeLimit", "chooseNegative", "n ≤ 256", "n ≤ 257"),
            ("priority", "prefer", "(0, n / bytes)", "(1, n)"),
            ("range", "requireIndex", "256 ≤ n", "255 ≤ n"),
        ]:
            block = SOURCE[SOURCE.index("pub " + theorem + " :"):].split("\n\n")[0]
            if before not in block:
                raise ValueError(before)
            key = "bad-" + label
            bad[key] = block.replace(before, after).replace(theorem, key)
        for i, bit in [(0, 11), (8, 20), (9, 21), (12, 13), (16, 12)]:
            first = 8*(i//8)
            name = f"linked{first}"
            block = cert[cert.index(f"pub {name} :"):].split("\n\n")[0]
            word = re.findall(r"\((\d+) [+] 0", block)[i-first]
            key = f"bad-actual{i}"
            bad[key] = block.replace(word, str(int(word) ^ (1 << bit)), 1).replace(name, key)
        check(root, SOURCE + "\n".join(bad.values()), bad)


if __name__ == "__main__":
    main()
