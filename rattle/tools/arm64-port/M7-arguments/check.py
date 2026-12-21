# SPDX-License-Identifier: Apache-2.0
"""Verify Rattle's internal register to stack transition."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import sys

import fixture

here = Path(__file__).resolve().parent
base = here.parents[2]
project = json.loads((here/"antt-project.json").read_text())
project["mounts"] = {k: str((here/v).resolve()) for k, v in project["mounts"].items()}


def compile_sample(root):
    obj = root/"app.o"
    subprocess.run([os.environ["RATTLE_BIN"], "build", "--threads", "1", "--crate-name", "app",
                    "--output", obj, "--unproved", "--target", "aarch64-macos", "--baseline",
                    "--notes", "--library-crates", "core", f"core={base}/library/core/src/lib.rt",
                    f"app={here}/app.rt,core"], check=True, timeout=900)
    return obj


def run(obj, root):
    runtime = base/"compiler/backend/runtime/darwin"
    subprocess.run(["clang", "-arch", "arm64", obj, runtime/"shim.c", runtime/"threads.c",
                    "-o", root/"app"], check=True)
    status = subprocess.run([root/"app"], timeout=30).returncode
    if status != 42:
        raise ValueError(f"nine-argument call returned {status}")


def check(root, model, mutations):
    (root/"antt-project.json").write_text(json.dumps(project))
    (root/"src").mkdir()
    path = root/"src/Lib.antt"
    path.write_text(model)
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", "src"]
    subprocess.run(cmd, cwd=root, check=True)
    for old, new, target in mutations:
        if model.count(old) != 1:
            raise ValueError(old)
        path.write_text(model.replace(old, new))
        p = subprocess.run(cmd, cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if p.returncode != 1 or f"in `{target}`" not in p.stdout:
            raise ValueError((target, p.stdout[:500]))
        print("Rejected", target, new)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    model = (here/"src/Lib.antt").read_text()
    model += "\n" + (here/"mixed.antt").read_text()
    mutations = [
        ("cond (ltb i 8) (floats i)", "cond (ltb i 9) (floats i)", "mixed-handoff"),
        ("vf gp current) (local (sp - 16) i)", "vf gp current) (local (sp - 16) 0)", "mixed-locals"),
        ("store 8 prev (fp - 96)", "store 8 prev (fp - 88)", "child-return"),
        ("store 8 saved (fp - 24)", "store 8 saved (fp - 16)", "caller-return"),
        ("cond (eqb x y) 0 1", "cond (eqb x y) 1 0", "matches"),
        ("104 + 8 * i", "96 + 8 * i", "protected"),
        ("(24 + 8 * i)", "(24 + 4 * i)", "spills"),
        ("load 8 result (sp - 8) ≡ lr", "load 8 result (sp - 16) ≡ lr", "nine"),
        ("(args (6 + k))\n\npub recover", "(args (5 + k))\n\npub recover", "recover"),
        ("fp + 16 + i * 8", "fp + 8 + i * 8", "addresses"),
        ("cond (ltb i 6) (regs i)", "cond (ltb i 7) (regs i)", "handoff"),
        ("(incoming fp (i - 6))", "(incoming fp (i - 5))", "handoff"),
    ]
    if len(sys.argv) > 2:
        raise SystemExit("usage: check.py [app.o]")
    if len(sys.argv) == 2 or "RATTLE_BIN" in os.environ:
        obj = Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else compile_sample(root)
        object_words = fixture.read(obj)
        run(obj, root)
        subprocess.run(["codesign", "--verify", root/"app"], check=True)
        if fixture.read(root/"app") != object_words:
            raise ValueError("object and executable disagree")
        extra, bad = fixture.evidence(*object_words)
        combined, more = fixture.combined(*object_words)
        extra += combined
        path, failures = fixture.comparisons(*object_words)
        extra += path
        exits, wrong = fixture.epilogues(*object_words)
        extra += exits
        bad += wrong
        bad += failures
        bad += more
        model += extra
        mutations += bad
        print("Checked baseline object, executable and exit status 42")
    check(root, model, mutations)
