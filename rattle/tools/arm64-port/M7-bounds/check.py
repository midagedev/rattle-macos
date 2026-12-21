# SPDX-License-Identifier: Apache-2.0
"""Run the bounds proof and require four broken versions to be rejected."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parent)
os.nice(10)
antt = Path(os.getenv("ANTT", "../../../build/cargo-mac/release/antt")).resolve()
command = [antt, "check", "-j", "1", "--no-cache", "src"]
subprocess.run(command, check=True)
model = Path("src/Lib.antt").read_text()
project = json.loads(Path("antt-project.json").read_text())
project["mounts"] = {k: str(Path(v).resolve()) for k, v in project["mounts"].items()}

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root / "src").mkdir()
    (root / "antt-project.json").write_text(json.dumps(project))
    for old, new, expected in [
        ("cond (test Lo i n)", "cond (test Lo n i)", "read-valid"),
        ("n) (some (load 8 m", "n) (some (load 4 m", "read-valid"),
        ("(base + 8 * i)", "(base + 4 * i)", "fits"),
        ("ℕ) → base % 8 ≡ 0 → base + 8 * n ≤ 2 ^ 64", "ℕ) → base % 8 ≡ 0 → base + 8 * n ≤ 2 ^ 64 + 16", "fits"),
        ("cond (ltb i n)", "cond (ltb i (n + 1))", "rejected"),
        ("(address base i) x) m", "(address base i) 0) m", "accepted"),
    ]:
        if model.count(old) != 1:
            raise SystemExit("review mutation: " + old)
        (root / "src/Lib.antt").write_text(model.replace(old, new))
        run = subprocess.run(command, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if run.returncode != 1 or f"in `{expected}`" not in run.stdout:
            raise SystemExit(f"expected rejection in {expected}: {run.stdout[:600]}")
        print("Rejected mutation in", expected)
