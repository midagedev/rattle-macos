# SPDX-License-Identifier: Apache-2.0
"""Checks the proofs about words, and refuses changed copies.

    check.py [--fresh] [--mutations] [--demo PROGRAM] [WORK]

ANTT names the checker. --fresh takes nothing from its cache. --demo compares the Low and the words of the
theorems with those that run.py's program prints. bootstrap/mounts/generate.sh has to run first.
"""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile

import project

ANTT = os.environ.get("ANTT", "antt")
FUNCTIONS = {"difference": "Difference", "sum_down": "SumDown"}

# (file, text, its replacement, the declaration that is refused)
MUTATIONS = [
    ("src/Numbers.antt", "[ 6, 3, 2", "[ 3, 6, 2", "is_home"),
    ("src/Difference.antt", "(reg 0) (reg 6) (reg 7)", "(reg 0) (reg 7) (reg 6)", "lies"),
    ("src/Difference.antt", "jcc Cond.Lo 1 2", "jcc Cond.Hs 1 2", "lies"),
    ("src/Difference.antt", "jcc Cond.Lo 1 2", "jcc Cond.Ls 1 2", "lies"),
    ("src/Difference.antt", "jcc Cond.Lo 1 2", "jcc Cond.Lo 2 1", "lies"),
    ("src/Difference.antt", "1409286243", "1409286275", "lies"),  # one word too far
    ("src/Difference.antt", "3407962118", "2334220294", "lies"),  # ADD for SUB
    ("src/Difference.antt", "3942711327", "3942776864", "lies"),  # CMP X1, X1 to X0
    ("src/SumDown.antt", "(reg 7) (reg 7) 1)", "(reg 7) (reg 7) 2)", "lies"),
    ("src/SumDown.antt", "jcc Cond.Ne 2 3", "jcc Cond.Hs 2 3", "lies"),
    ("src/SumDown.antt", "Inst.Op (Op.Const (reg 0) 0)", "Inst.Op (Op.Const (reg 0) 1)", "lies"),
    ("src/SumDown.antt", "1426063233", "1426063201", "lies"),  # the loop leaves out a line
    ("src/Theorem.antt", "0xF940021E", "0xF940061E", "returns"),  # the word above the return address
    ("src/Theorem.antt", "0x910023FF", "0x910043FF", "returns"),  # SP goes too far
    ("src/Theorem.antt", "link_return = [ 0xD65F03C0 ]", "link_return = [ 0xD65F03A0 ]",
     "difference_is_emitted_by_link"),  # RET X29
    ("src/Theorem.antt", "results = [ gpr 0 ]", "results = [ gpr 2 ]", "gives"),
    ("src/Linked.antt", "cpu.registers.x 30 % 2 ^ 64\n", "cpu.registers.x 29 % 2 ^ 64\n", "leaves"),
    ("a64_target/src/specs/Meaning.antt", "c = leb b a;", "c = leb a b;", "same_flags"),
    ("a64_target/src/specs/Meaning.antt", "saved = [ 3, 5,", "saved = [ 5,", "saved_back"),
]


def check(root, module, *options):
    result = subprocess.run([ANTT, "check", "-j", "1", *options, f"src/{module}.antt"], cwd=root,
                            stdin=subprocess.DEVNULL, capture_output=True, text=True)
    return result.returncode, result.stdout + result.stderr


def accept(root, *options):
    modules = re.findall(r"^pub mod (\w+)", (root / "src/Lib.antt").read_text(), re.M)
    for module in modules:
        code, text = check(root, module, *options)
        counts = re.search(r"(\d+) declaration\(s\) admitted, 0 rejected, 0 with holes", text)
        if code or not counts:
            raise SystemExit(f"{module} ended with {code}:\n{text[:5000]}")
        print(f"{module}: {counts[0]}", flush=True)


def mutate(root):
    for number, (file, old, new, says) in enumerate(MUTATIONS):
        path = root / file
        real = path.resolve()
        text = real.read_text()
        if old not in text:
            raise SystemExit(f"change {number}: {file} has no {old!r}")
        path.unlink()
        path.write_text(text.replace(old, new, 1))
        # The theorem last, and before it the modules that it needs: the first refusal counts.
        for module in ("Numbers", "Operations", "Opened", "Linked", "Difference", "SumDown", "Theorem"):
            code, out = check(root, module)
            refusals = [r for r in re.findall(r"^\S*?\.antt:\d+:\d+: (?!note)(?!warning).*", out, re.M)]
            if code:
                break
        path.unlink()
        path.symlink_to(real)
        if not code or not refusals or f"`{says}`" not in refusals[0]:
            raise SystemExit(f"change {number} to {file} was not refused in `{says}`: {out[:3000]}")
        print(f"changed {file}, {new!r}: `{says}` of {module} refused", flush=True)


def squeeze(text):
    return re.sub(r"\s+", "", text)


def compare(program):
    """The theorems are about what the passes and the emitter give, not about words written for the proof."""
    lines = subprocess.run([program], capture_output=True, text=True, check=True).stdout.splitlines()
    theorem = (project.HERE / "src/Theorem.antt").read_text()
    returns = [[int(w, 16) for w in re.search(rf"^{kind}_return = \[(.*?)\]", theorem, re.M)[1].split(",")]
               for kind in ("link", "stack")]
    for name, module in FUNCTIONS.items():
        number = next(k for k, line in enumerate(lines) if line.split()[0] == name)
        text = (project.HERE / f"src/{module}.antt").read_text()
        body = [int(w) for w in re.search(r"^body = \[(.*?)\]", text, re.M | re.S)[1].split(",")]
        printed = [[int(w) for w in part.split()] for part in lines[number].split("|")[1:]]
        if printed != [body + end for end in returns]:
            raise SystemExit(f"{name}: the program gives other words: {printed}")
        blocks = re.search(r"  blocks = (\[.*?\]);\n  outgoing = 0;\n  area = 0;", text, re.S)[1]
        if squeeze("low 0 0" + blocks) != squeeze(lines[number + 1]):
            raise SystemExit(f"{name}: the program gives other Low: {lines[number + 1]}")
        print(f"{name}: the theorem has the program's Low and words", flush=True)


def main(options, work):
    root = project.make(work)
    if options.demo:
        compare(options.demo)
    accept(root, *(["--no-cache"] if options.fresh else []))
    if options.mutations:
        mutate(root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fresh", action="store_true")
    parser.add_argument("--mutations", action="store_true")
    parser.add_argument("--demo", type=Path)
    parser.add_argument("work", nargs="?")
    given = parser.parse_args()
    if given.work:
        main(given, given.work)
    else:
        with tempfile.TemporaryDirectory() as folder:
            main(given, folder)
