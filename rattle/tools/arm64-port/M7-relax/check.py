# SPDX-License-Identifier: Apache-2.0
"""Check the parametric proof and refute altered word-layout claims."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent

# Each concrete equality has one false replacement result. Include both
# inclusive lower and exclusive upper limits of each signed field.
CASES = {
    "compact-min": ("short 262144 0", "true", "false"),
    "compact-below": ("short 262145 0", "false", "true"),
    "compact-max": ("short 0 262143", "true", "false"),
    "compact-above": ("short 0 262144", "false", "true"),
    "wide-min": ("long 33554431 0", "true", "false"),
    "wide-below": ("long 33554432 0", "false", "true"),
    "wide-max": ("long 0 33554432", "true", "false"),
    "wide-above": ("long 0 33554433", "false", "true"),
    "sticky": ("promote 2 8 8", "2", "1"),
    "required": ("promote 1 0 262144", "2", "1"),
    "new-forward": ("proposal true 4 262148", "pos 262144", "pos 262143"),
    "old-forward": ("proposal false 4 262148", "pos 262143", "pos 262144"),
    "new-back": ("proposal true 262145 0", "negative 262146", "negative 262145"),
    "self": ("proposal true 5 5", "negative 1", "pos 0"),
    "half-open": ("span edited 1 3", "6", "15"),
    "signed": ("delta edited 4 1", "negative 6", "pos 6"),
    "empty": ("delta edited 2 3", "pos 0", "negative 1"),
    "original-fit": ("short (pc cascade 0) (pc cascade 3)", "true", "false"),
    "initial-miss": ("short (pc cascade 1) (pc cascade 4)", "false", "true"),
    "new-miss": ("short (pc once 0) (pc once 3)", "false", "true"),
    "still-mandatory": ("short (pc twice 1) (pc twice 4)", "false", "true"),
    "unneeded": ("promote 1 0 262143", "1", "2"),
    "cost": ("pc twice 4", "262147", "262146"),
    "before-site": ("pc (widen edited 1) 1", "7", "8"),
    "after-site": ("pc (widen edited 1) 4", "14", "13"),
}


def fixtures(wrong):
    src = """
abbrev pub edited : Widths
edited i = cond (eqb i 0) 7 (cond (eqb i 1) 1
    (cond (eqb i 2) 0 (cond (eqb i 3) 5 9)))

abbrev pub cascade : Widths
cascade i = cond (eqb i 2) 262141 (cond (eqb i 3) 2 1)

abbrev pub once : Widths
once = widen cascade 1

abbrev pub twice : Widths
twice = widen once 0

-- Site 0 starts in range but is forced by the necessary promotion at 1.
pub cascade-forced : (edge : Edge) (bound : Widths) →
    edge 0 3 → edge 1 4 → Subplan cascade bound → Feasible edge bound →
    (bound 0 ≡ 2) × (bound 1 ≡ 2)
cascade-forced edge bound a b le ok =
    let one = forced edge cascade bound 1 4 b le ok refl in
    let lift : Subplan once bound = λ i. grind (one, le i) in
    (forced edge once bound 0 3 a lift ok refl, one)
"""
    for name, (claim, expected, bad) in CASES.items():
        src += f"\npub probe-{name} : {claim} ≡ {bad if wrong else expected}\nprobe-{name} = refl\n"
    return src


def main():
    config = json.loads((HERE/"antt-project.json").read_text())
    config["mounts"] = {k: str((HERE/v).resolve()) for k, v in config["mounts"].items()}
    source = (HERE/"src/Lib.antt").read_text()
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        (root/"antt-project.json").write_text(json.dumps(config))
        (root/"src").mkdir()
        path = root/"src/Lib.antt"
        cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-cache", "--no-advice", path]
        path.write_text(source + fixtures(False))
        subprocess.run(cmd, check=True, timeout=600)
        path.write_text(source + fixtures(True))
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        log = result.stdout + result.stderr
        missing = [name for name in CASES if f"in `probe-{name}`" not in log]
        if result.returncode != 1 or missing:
            raise ValueError((missing, log[:1000]))
        print(f"Rejected {len(CASES)} mutated layout and displacement claims")


if __name__ == "__main__":
    main()
