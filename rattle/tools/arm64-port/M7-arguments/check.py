# SPDX-License-Identifier: Apache-2.0
"""Verify Rattle's internal register to stack transition."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

here = Path(__file__).resolve().parent
base = here.parents[2]
project = json.loads((here/"antt-project.json").read_text())
project["mounts"] = {k: str((here/v).resolve()) for k, v in project["mounts"].items()}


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
    mutations = [
        ("(24 + 8 * i)", "(24 + 4 * i)", "spills"),
        ("load 8 result (sp - 8) ≡ lr", "load 8 result (sp - 16) ≡ lr", "nine"),
        ("(args (6 + k))\n\npub recover", "(args (5 + k))\n\npub recover", "recover"),
        ("fp + 16 + i * 8", "fp + 8 + i * 8", "addresses"),
        ("cond (ltb i 6)", "cond (ltb i 7)", "handoff"),
        ("(incoming fp (i - 6))", "(incoming fp (i - 5))", "handoff"),
    ]
    check(root, model, mutations)
