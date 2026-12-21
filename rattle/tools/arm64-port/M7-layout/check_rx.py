# SPDX-License-Identifier: Apache-2.0
"""Check the RX bridge as a separate Loaded module with a signed trace."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from checked_layout import CHILD, PARENT, PCS, TRAP, execution_layout
from macho_facts import trace_words


def consumer(expected):
    names = ", ".join(f"fetch-{i}, rx-{i}" for i in range(len(PCS)))
    src = f"""pub mod Loaded
from MirStep.Loaded use text-end, read-image, read-rx, trace-pc, rx-fetch, {names}
from Prim.Native.Nat use ℕ, ◌%◌, ◌+◌, ◌≤◌, ◌^◌
from std.Path use ◌≡◌, refl, ap, ◌∙◌
from std.Option use some
from std.Bool use false

pub outside-trace :
    (trace-pc {CHILD+1} ≡ false) × (trace-pc {CHILD+68} ≡ false)
    × (trace-pc {PARENT+60} ≡ false) × (trace-pc {TRAP+4} ≡ false)
outside-trace = (refl, refl, refl, refl)
"""
    for i, p in enumerate(PCS):
        src += f"""
pub word-{i} : (z : ℕ) → text-end + z ≤ 2 ^ 64 → z % 4 ≡ 0 →
    read-rx z ({p} + z) ≡ some {expected[p]}
word-{i} z fits aligned = rx-{i} z fits aligned ∙ ap some (fetch-{i} z fits)
"""
    return src


def main(exe):
    subprocess.run(["codesign", "-v", exe], check=True)
    data = exe.read_bytes()
    expected, _ = trace_words(exe)
    loaded = execution_layout(data, expected)
    for wrong in (CHILD+2, CHILD+68, PARENT+60, TRAP+4):
        bad = {**expected, wrong: expected[TRAP]}
        del bad[TRAP]
        try:
            execution_layout(data, bad)
        except ValueError as err:
            if not str(err).startswith("expected the exact"):
                raise
        else:
            raise ValueError("wrong PC set accepted")
    steps = Path(__file__).resolve().parent.parent/"M7-steps"
    config = json.loads((steps/"antt-project.json").read_text())
    config["name"] = "MirStep"
    config["mounts"] = {k: str((steps/v).resolve()) for k, v in config["mounts"].items()}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"antt-project.json").write_text(json.dumps(config))
        src = root/"src"
        src.mkdir()
        (src/"Loaded.antt").write_text(loaded)
        path = src/"Lib.antt"
        good = consumer(expected)
        path.write_text(good)
        cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-cache"]
        subprocess.run([*cmd, src], check=True, timeout=180)
        # Use the public lemma at a misaligned PC or slide, the gap after
        # the child and a substituted fetch index for the overflow handler.
        mutants = {}
        for label, z, pc in [("misaligned", 2, CHILD), ("gap", 0, CHILD+68),
                             ("unaligned-pc", 0, PARENT+2)]:
            mutants[label] = f"""
pub {label} : text-end + {z} ≤ 2 ^ 64 → read-rx {z} ({pc} + {z}) ≡ some (read-image {z} ({pc} + {z}))
{label} fits = rx-fetch {z} {pc} fits refl refl
"""
        mutants["wrong-index"] = f"""
pub wrong-index : (z : ℕ) → text-end + z ≤ 2 ^ 64 → z % 4 ≡ 0 →
    read-rx z ({TRAP} + z) ≡ some {expected[TRAP]}
wrong-index z fits aligned = rx-32 z fits aligned ∙ ap some (fetch-31 z fits)
"""
        path.write_text(good + "".join(mutants.values()))
        test = subprocess.run([*cmd, "--no-advice", path], capture_output=True, text=True, timeout=180)
        log = test.stdout + test.stderr
        missing = [label for label in mutants if f"in `{label}`" not in log]
        if test.returncode != 1 or missing:
            raise ValueError((missing, log[:800]))
        print("Checked 33 RX/word equalities, rejected four PC sets and four proof mutations")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: check_rx.py SIGNED_TRACE_EXECUTABLE")
    main(Path(sys.argv[1]))
