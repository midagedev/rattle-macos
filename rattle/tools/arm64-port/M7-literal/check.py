#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run six ARM64 literal load forms and check linked words and data via AnTT."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = (HERE/"src/Lib.antt").read_text()
KINDS = ("w", "x", "sw", "s", "d", "q")


def instruction(kind, reg, delta):
    mnemonic = "ldrsw" if kind == "sw" else "ldr"
    bank = "x" if kind == "sw" else kind
    number = "zr" if reg == 31 and bank in ("w", "x") else str(reg)
    return f"{mnemonic} {bank}{number}, #{delta}"


def text(path):
    words = {}
    for row in subprocess.check_output(["otool", "-t", path], text=True).splitlines():
        fields = row.split()
        if fields and re.fullmatch("[a-f0-9]{16}", fields[0]):
            for i, word in enumerate(fields[1:]):
                words[int(fields[0], 16)+4*i] = int(word, 16)
    return words


def apple(root):
    lines, expected = [".text"], {}
    for kind, opcode in zip(KINDS, [0x18, 0x58, 0x98, 0x1c, 0x5c, 0x9c], strict=True):
        for rt in (0, 3, 16, 30, 31):
            for distance in (-1048576, -1048572, -4, 0, 4, 1048568, 1048572):
                lines.append(instruction(kind, rt, distance))
                expected[len(expected)*4] = opcode << 24 | ((distance//4) % 524288) << 5 | rt
    obj = root/"boundary.o"
    subprocess.run(["clang", "-arch", "arm64", "-x", "assembler", "-c", "-", "-o", obj],
                   input="\n".join(lines)+"\n", text=True, check=True)
    if text(obj) != expected:
        raise ValueError("unexpected boundary encoding")
    print(f"{len(expected)} Apple assembler words matched")


def fixture(root):
    asm, decl, calls, cases = [".text"], ["#include <stdint.h>"], [], []
    for index, kind in enumerate(KINDS):
        vector = index >= 3
        for rt in (3, 31):
            for backwards in (False, True):
                delta = -20 if backwards else 12
                lo = 0xfedcba9880000003 if backwards else 0x123456787fffffff
                hi = 0x8877665544332211
                literal = f".quad {lo}, {hi}"
                name = f"literal{len(cases)}"
                decl.append(f"extern void {name}(uint64_t *);")
                asm.append(".p2align 4")
                if backwards:
                    asm.append(literal)
                asm.extend([f".globl _{name}", f"_{name}:",
                            f"movi v{rt}.16b, #255" if vector else "mov x3, #-1",
                            instruction(kind, rt, delta),
                            f"str q{rt}, [x0]" if vector else "stp x3, xzr, [x0]", "ret"])
                if not backwards:
                    asm.append(literal)
                expected = lo if kind in ("d", "q", "x") else lo & 0xffffffff
                if kind == "sw" and expected >> 31:
                    expected |= 0xffffffff00000000
                if not vector and rt == 31:
                    expected = 0xffffffffffffffff
                high = hi if kind == "q" else 0
                calls.append(f"{name}(r); if (r[0] != {expected}ULL || r[1] != {high}ULL) return {len(cases)+1};")
                cases.append((name, index, rt, delta, lo, hi))
    (root/"probe.S").write_text("\n".join(asm)+"\n")
    (root/"main.c").write_text("\n".join(decl + ["int main(void) { _Alignas(16) uint64_t r[2];",
                                                *calls, "return 0; }"]))
    exe = root/"probe"
    subprocess.run(["clang", "-arch", "arm64", "probe.S", "main.c", "-o", exe], cwd=root, check=True)
    subprocess.run([exe], timeout=10, check=True)
    print(f"{len(cases)} native linked literal loads passed")
    names = {}
    for line in subprocess.check_output(["nm", "-n", exe], text=True).splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[2].startswith("_literal"):
            names[parts[2][1:]] = int(parts[0], 16)
    words = text(exe)
    result = ""
    for name, index, rt, delta, lo, hi in cases:
        pc = names[name]+4
        a = pc+delta
        value = sum(words[a+4*i] << (32*i) for i in range(4))
        if value != lo + (hi << 64):
            raise ValueError("wrong pool bytes")
        width = [4, 8, 4, 4, 8, 16][index]
        payload = value % (256**width)
        word = words[pc]
        observed = f"sign32 {payload}" if index == 2 else str(payload)
        proof = f"roundtrip {width} m {a} {payload} omega"
        if index == 2:
            proof = f"rw ({proof}) refl"
        result += f"""
pub {name} : (m : Bytes) →
    ({word} + 0 ≡ encode {index//3} {index%3} {rt} {(delta//4)%524288}) ×
    (target {pc} {word} ≡ {a}) ×
    (value (store {width} m {a} {payload}) {pc} {word} ≡ {observed})
{name} m = (refl, refl, {proof})
"""
    return result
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
        apple(root)
        samples = fixture(root)
        check(root, SOURCE + samples)
        bad = {}
        for label, theorem, good, wrong in [
            ("bank", "fields", "67108864 % 2", "134217728 % 2"),
            ("reg", "fields", "w % 32", "w % 16"),
            ("scale", "forward", "k * 4", "k * 8"),
            ("base", "backward", "2 ^ 64 + pc -", "2 ^ 64 + pc + 4 -"),
            ("low", "rejectedLow", "1048576 < pc", "1048576 ≤ pc"),
            ("high", "rejectedHigh", "1048576 ≤ dest", "1048572 ≤ dest"),
            ("alignment", "unaligned", "dest % 4", "dest % 8"),
            ("sign", "negative", "≡ 4294967295", "≡ 0"),
            ("word", "kinds", "≡ sign32 (load 4 m a)", "≡ load 4 m a"),
            ("quad", "kinds", "≡ load 16 m a", "≡ load 8 m a"),
            ("zr", "discard", "w % 32 ≡ 31", "w % 32 ≡ 30"),
            ("simd", "lane", "w % 32 ≡ 31", "w % 32 ≡ 30"),
        ]:
            block = SOURCE[SOURCE.index(f"pub {theorem} :"):].split("\n\n")[0]
            if good not in block:
                raise ValueError(good)
            key = "bad-" + label
            bad[key] = block.replace(good, wrong).replace(theorem, key)
        # Mutate the address claim of an actual negative LDRSW case.
        block = samples[samples.index("pub literal9 :"):].split("\n\n")[0]
        bad["bad-pool"] = re.sub(r"(target \d+ \d+ ≡ )(\d+)",
                                 lambda m: m[1] + str(int(m[2])+4),
                                 block.replace("literal9", "bad-pool"))
        check(root, SOURCE + "\n".join(bad.values()), bad)


if __name__ == "__main__":
    main()
