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

SAVED = "saved = [ 3, 5, 12, 13, 14, 15 ];"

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
    ("src/Linked.antt", "cpu.registers.x 30 % 2 ^ 64) cpu.bytes", "cpu.registers.x 29 % 2 ^ 64) cpu.bytes", "leaves"),
    ("assembler/src/specs/Arm64.antt", "link = λ r. r.x 30", "link = λ r. r.x 29", "leaves"),
    ("o3_interface/src/specs/Return.antt", "size = 8;", "size = 0;", "called"),
    ("o3_interface/src/specs/Return.antt", "size = 0;", "size = 8;", "top_is"),
    ("a64_target/src/specs/Meaning.antt", "c = leb b a;", "c = leb a b;", "same_flags"),
    ("a64_target/src/specs/Meaning.antt", "saved = [ 3, 5,", "saved = [ 5,", "saved_back"),
    ("a64_target/src/specs/Meaning.antt", SAVED, "saved = [];", "saved_back"),
    ("src/Program.antt", "Runtime.Fill) = at_fill", "Runtime.Fill) = at_compare", "host"),
    ("src/Witness.antt", "stack_address + 4112", "stack_address + 4096", "is_at_entry"),
    ("src/Witness.antt", "stack_bytes - 8", "stack_bytes - 16", "is_at_entry"),
    ("src/Witness.antt", "stack_bytes - 16", "stack_bytes - 24", "is_at_entry_by_link"),
    ("src/Steps.antt", "[ 7, above ]", "[ 8, above ]", "difference_up"),
]

# What the theorems assume. `grind` must not get a contradiction from any of it: a contradiction would make the
# theorems empty. Witness.antt is the proof that there is none; this says at once where it is, if there is one.
# The last one is contradictory, so that a search that finds nothing for another reason is seen.
ALARM = """from Prim.Native.Nat use ℕ
from A64Words.Host use A64, scene_of
from A64Words.Leaf pushed use Leaf
from A64Words.Loaded use code_from
from A64Words.Theorem use names
from Rattle.a64_target.specs.Meaning use a64
from Rattle.assembler.specs.Arm64 use chip
from Rattle.assembler.specs.Assembler use HasFragment, Is
from Rattle.assembler.specs.Instructions use Instruction, Syscall
from Rattle.assembler.specs.Loaded use IsLoaded, Linked
from Rattle.assembler.specs.Theorem use follows
from Rattle.o3_interface.specs.Boundary use IsAtEntry
from Rattle.o3_interface.specs.Frame use CpuOf, IsSane, frame_at
from Rattle.o3_interface.specs.Return use pushed
from Rattle.wide_low.specs.Graph use Graph
from Rattle.wide_run.specs.Run use Floats
from Rattle.x64_refinement.specs.Internal.Memory.Routines use CompareRoutine, CopyRoutine, FillRoutine, RemainderRoutine
from Rattle.x64_refinement.specs.Internal.TableRuntime use HasTableRuntime
from Rattle.x64_refinement.specs.Linking use IsLinked, Linking
from RattleFunction.Processor use Setting
from std.List use List

from_linked : (linked : Linked) → ⊥
from_linked linked = grind (linked)

from_host : (linked : Linked) → A64 linked → ⊥
from_host linked it = grind (it)

from_leaf : Leaf → ⊥
from_leaf it = grind (it)

from_copy : (linked : Linked) (at : ℕ) → HasFragment linked at CopyRoutine → ⊥
from_copy linked at it = grind (it)

from_fill : (linked : Linked) (at : ℕ) → HasFragment linked at FillRoutine → ⊥
from_fill linked at it = grind (it)

from_compare : (linked : Linked) (at : ℕ) → HasFragment linked at CompareRoutine → ⊥
from_compare linked at it = grind (it)

from_remainder : (linked : Linked) (at : ℕ) → HasFragment linked at RemainderRoutine → ⊥
from_remainder linked at it = grind (it)

from_linking : (linking : Linking) (linked : Linked) (setting : Setting) → IsLinked linking linked setting → ⊥
from_linking linking linked setting it = grind (it)

from_tables : (linking : Linking) (linked : Linked) (setting : Setting) (it : IsLinked linking linked setting)
    → HasTableRuntime linked chip follows linking setting it.has_code → ⊥
from_tables linking linked setting it tables = grind (it, tables)

from_loaded : (linked : Linked) (entry : ℕ) (words : List ℕ) → IsLoaded linked entry (code_from words) → ⊥
from_loaded linked entry words it = grind (it)

mod _ (linked : Linked) (it : A64 linked) (floats : Floats) (graph : Graph a64) (entry : ℕ)
    (start : CpuOf (scene_of it names floats entry 0 graph)) where
  from_start : IsAtEntry (frame_at (scene_of it names floats entry 0 graph) start 0) → ⊥
  from_start at = grind (at)

  from_bytes : IsSane it.setting start.bytes → ⊥
  from_bytes sane = grind (sane)

control_syscall : (linked : Linked) (at : ℕ) → HasFragment linked at (Is Syscall) → ⊥
control_syscall linked at it = grind (it)
"""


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


def alarm(root):
    lib = root / "src/Lib.antt"
    real = lib.resolve()
    text = real.read_text()
    lib.unlink()
    lib.write_text(text + "mod Alarm\n")
    (root / "src/Alarm.antt").write_text(ALARM)
    names = re.findall(r"^ *(\w+) : .*", ALARM, re.M)
    _, text = check(root, "Alarm")
    (root / "src/Alarm.antt").unlink()
    lib.unlink()
    lib.symlink_to(real)
    # NoProofFound: the search ended. TacticRefused: it was given up, which says less.
    found = re.findall(r"^\S*?\.antt:\d+:\d+: (\w+): in `(\w+)`", text, re.M)
    reasons = {name: why for why, name in found}
    refused = {name for name, why in reasons.items() if why in ("NoProofFound", "TacticRefused")}
    wanted = {name for name in names if name.startswith("from_")}
    counts = re.search(r"(\d+) declaration\(s\) admitted, (\d+) rejected, 0 with holes", text)
    # A `use` line that applies a module counts as a declaration, so the control is asked for by name.
    controls = set(names) - wanted
    if refused != wanted or controls & set(reasons) or not counts or int(counts[2]) != len(wanted):
        raise SystemExit(f"a premise is contradictory, or the alarm is broken: {sorted(wanted ^ refused)}\n{text[:4000]}")
    given_up = sorted(name for name, why in reasons.items() if why == "TacticRefused")
    print(f"alarm: no contradiction found in {len(wanted)} premises (search given up: {', '.join(given_up)}), "
          "and one in the control", flush=True)


def mutate(root):
    for number, (file, old, new, says) in enumerate(MUTATIONS):
        path = root / file
        real = path.readlink() if path.is_symlink() else None
        text = path.read_text()
        if old not in text:
            raise SystemExit(f"change {number}: {file} has no {old!r}")
        path.unlink()
        path.write_text(text.replace(old, new, 1))
        # The theorem last, and before it the modules that it needs: the first refusal counts.
        for module in ("Same", "Numbers", "Operations", "Opened", "Linked", "Difference", "SumDown", "Theorem",
                       "Program", "Witness", "Steps"):
            code, out = check(root, module)
            refusals = [r for r in re.findall(r"^\S*?\.antt:\d+:\d+: (?!note)(?!warning).*", out, re.M)]
            if code:
                break
        path.unlink()
        if real:
            path.symlink_to(real)
        else:
            path.write_text(text)
        if not code or not refusals or f"`{says}`" not in refusals[0]:
            raise SystemExit(f"change {number} to {file} was not refused in `{says}`: {out[:3000]}")
        print(f"changed {file}, {new!r}: `{says}` of {module} refused", flush=True)


def control(root):
    """A comment changes nothing, so a refusal isn't only of a file that was touched."""
    for file in dict.fromkeys(row[0] for row in MUTATIONS):
        path = root / file
        text = path.read_text()
        path.unlink()
        path.write_text(text + "-- A comment.\n")
    accept(root)
    print("control: with a comment in each of these files all is accepted", flush=True)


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
    alarm(root)
    if options.mutations:
        mutate(root)
        control(root)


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
