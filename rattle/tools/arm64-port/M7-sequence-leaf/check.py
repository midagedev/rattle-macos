#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the CPU proofs and the adapter against retained typed-i signatures."""
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import tempfile

import sequence_leaf as leaf

PORT = leaf.HERE.parent
ARM_HEADER = """from Prim.Native.Nat use ℕ
from native.List use get_or
from std.List use List, [], ◌∷◌
from std.Bool use true
from std.Path use ◌≡◌
from Validate.SequenceMir use Test

"""
PORTABLE_IMPORTS = """
from std.Bool use Bool
from RattleLanguage.Syntax use Function
from RattleDenotation.Context use Context
from Prim.Native.Nat use ◌^◌, ◌+◌, ◌≤◌, ◌<◌, ◌%◌
from Validate.OracleMapped use Mapped, mapped, shifted-run
from Validate.Bridge use fetch
from ValidateLeaf use Store, run, cpu, Safe
from ValidateLeaf.Wide use runWide, fuelWide, SafeWide
from ValidateLeaf.Pair use runPair, fuelPair, pair, SafePair
from ValidateLeaf.Logical use runLogical, fuel as logical-fuel
from ValidateLeaf.Compare use runCompare, fuel as compare-fuel
from ValidateLeaf.Select use runSelect, fuel as select-fuel
from std.List use List
"""


def conditional(report, proposal, typed):
    # The portable checker has no native grammar. Quantify over the
    # decoder and exactly the statements that native VTyped must prove.
    code = leaf.render(report, proposal)
    start = code.index("abbrev pub Returns")
    header = re.sub(r"^from Rattle\.mir\.specs\.(VLib|VTyped|Probe) use .*\n",
                    "", code[:start], flags=re.M)
    header = header.replace("Rattle.mir.specs.V", "Validate.")
    header = header.replace("from Validate.Wide use byteLane, half, single, full\n", "")
    header = header.replace("from std.Path use ◌≡◌, refl, subst", "from std.Path use subst")
    header = header.replace("from std.Bool use true, false\n", "") + PORTABLE_IMPORTS
    signatures = dict(re.findall(r"^pub typed-(\d+) : (.*?)\ntyped-\1 ", typed, re.M | re.S))
    calls = list(leaf._calls(report, proposal))
    refs = dict.fromkeys(i for _, i, *_ in calls)
    fields = ["pub record Premises (decoded : List ℕ → Function) : Type 0 where"]
    for i in refs:
        fields.append(f"    pub typed-{i} : " + signatures[str(i)].replace("\n", "\n    "))
    body = code[start:]
    binders = "(decoded : List ℕ → Function) → Premises decoded → "
    body = re.sub(r"^(pub meaning-\d+ : |pub meanings : )", r"\1" + binders, body, flags=re.M)
    body = re.sub(r"^meaning-(\d+) ctx =", r"meaning-\1 decoded given ctx =", body, flags=re.M)
    body = body.replace("let typed = typed-", "let typed = given.typed-")
    body = body.replace("meanings = ", "meanings decoded given = ")
    body = re.sub(r"\(meaning-(\d+),", r"(meaning-\1 decoded given,", body)
    return header, "\n".join(fields) + "\n\n" + body


def verify(work, verdict, proposal, negative):
    report = json.loads((work / "portable/report.json").read_text())
    data = verdict.read_bytes()
    mir = runpy.run_path(str(PORT / "M7-sequence-mir/sequence_mir.py"))
    tests = mir["render"](data, report, proposal)["SequenceMir"]
    arm = (PORT / "M7-sequence-arm/SequenceARM.antt").read_text()
    predicates = arm[arm.index("abbrev pub All"):arm.index("abbrev pub code")]
    header, claims = conditional(report, proposal, (work / "VTyped.antt").read_text())
    cases = (leaf.HERE / "Cases.antt").read_text() if negative else ""
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        src = root / "src"
        shutil.copyfile(work / "portable/antt-project.json", root / "antt-project.json")
        shutil.copytree(work / "portable/src", src)
        shutil.copyfile(leaf.HERE / "Oracle.antt", src / "Oracle.antt")
        shutil.copyfile(PORT / "M7-validate-leaf/FetchSlide.antt", src / "FetchSlide.antt")
        shutil.copyfile(leaf.HERE / "Mapped.antt", src / "OracleMapped.antt")
        (src / "SequenceMir.antt").write_text(tests)
        (src / "SequenceARM.antt").write_text(ARM_HEADER + predicates)
        lib = src / "Lib.antt"
        modules = "pub mod Oracle\npub mod SequenceMir\npub mod SequenceARM\n"
        modules += "pub mod FetchSlide\npub mod OracleMapped\n"
        for j, _, _, x, y, v in leaf._calls(report, proposal):
            claims += f"""
pub slid-{j} : Mapped machine-{j}.op test-{j}.pc {x} {y} {v} 16384
slid-{j} = mapped groups test-{j}.pc {x} {y} {v} machine-{j} 16384 refl omega
"""
        text = lib.read_text().replace("abbrev pub groups :", modules + header + "\nabbrev pub groups :")
        lib.write_text(text + "\n" + claims + "\n" + cases)
        expected = set(re.findall(r"^pub (bad-[a-z0-9-]+) :", cases, re.M))
        run = subprocess.run([os.environ.get("ANTT", "antt"), "check", "-j", "1", "--no-cache",
                              "--no-advice", "src/Lib.antt"], cwd=root, text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        seen = set(re.findall(r"in `(bad-[a-z0-9-]+)`", run.stdout))
        if (run.returncode != int(bool(expected)) or seen != expected or "not accepted:" in run.stdout
                or "DependsOnUnadmitted" in run.stdout
                or f"{len(expected)} rejected, 0 with holes" not in run.stdout):
            raise RuntimeError(run.stdout)
        print(run.stdout.splitlines()[-1].split(";")[0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path, help="retained native matrix certificate with VTyped.antt")
    parser.add_argument("verdict", type=Path, help="signed program's retained MIR file")
    parser.add_argument("--negative", action="store_true")
    args = parser.parse_args()
    mir = runpy.run_path(str(PORT / "M7-sequence-mir/sequence_mir.py"))
    verify(args.work, args.verdict, mir["manifest"](args.verdict.read_bytes()), args.negative)
