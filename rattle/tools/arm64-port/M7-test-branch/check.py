# SPDX-License-Identifier: Apache-2.0
"""Check the public CBZ/CBNZ and TBZ/TBNZ encoders against the transition model."""
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ENC = HERE.parents[2]/"compiler/backend/arm64/encode/src"


def encoder():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for name in ("branch", "data", "imm", "memory", "float"):
            (root/f"{name}.rs").write_bytes((ENC/f"{name}.rt").read_bytes())
        lib = re.sub(r"^#!.*$", "", (ENC/"lib.rt").read_text(), flags=re.M)
        (root/"main.rs").write_text(lib + "\n" + (HERE/"probe.rs").read_text())
        subprocess.run(["rustc", "--edition=2024", "-O", "-C", "overflow-checks=yes",
                        "main.rs", "-o", "probe"], cwd=root, check=True)
        subprocess.run([root/"probe"], check=True, timeout=90)


def prove(bits):
    template = (HERE/"step.smt2").read_text()
    high = 1 << (bits-1)
    params = dict(TOP=bits+1, EXT=62-bits, PAD=32-bits, LAST=bits-1, END=bits+4,
                  BASE="#b011011" if bits == 14 else "#b011010",
                  EXPECTED="#b011011" if bits == 14 else "#b011010",
                  BIT_TEST="true" if bits == 14 else "false",
                  LOW=f"#x{(1<<64)-high:016x}", HIGH=f"#x{high:016x}")
    for token, val in params.items():
        template = template.replace(token, str(val))
    def check(program, expected):
        result = subprocess.run(["z3", "-in"], input=program, capture_output=True,
                                text=True, timeout=40)
        if result.returncode or result.stdout.strip() != expected:
            raise ValueError((bits, expected, result.stdout, result.stderr))
    check(template, "unsat")
    mutations = [("(_ bv5 32)", "(_ bv4 32)"), ("(bvslt q", "(bvsle q"),
                 ("(bvadd pc (ite (= decoded-test", "(bvadd pc (ite (distinct decoded-test"),
                 ("offset (_ bv4 64)", "offset (_ bv8 64)"),
                 ("(concat high ", "(concat #b0 "),
                 ("(concat high "+params["BASE"], "(concat high #b011000")]
    mutations.append(("ins) #b11111)", "ins) #b11110)"))
    if bits == 14:
        mutations.append(("((_ extract 4 0) selector)", "((_ extract 5 1) selector)"))
    for before, after in mutations:
        if template.count(before) != 1:
            raise ValueError(before)
        check(template.replace(before, after), "sat")
    print(bits, "bit distance, no counterexample and", len(mutations), "mutations detected")


if __name__ == "__main__":
    encoder()
    for width in (14, 19):
        prove(width)
