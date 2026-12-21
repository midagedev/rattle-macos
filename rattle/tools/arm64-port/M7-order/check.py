# SPDX-License-Identifier: Apache-2.0
"""Check finite ordered relay histories and independent weakened assumptions."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

here = Path(__file__).resolve().parent
model = (here / "src/Lib.antt").read_text()
project = json.loads((here / "antt-project.json").read_text())
project["mounts"] = {k: str((here / v).resolve()) for k, v in project["mounts"].items()}
cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1"]
subprocess.run(cmd + [here / "src"], check=True)

for old, new, name in [
    ("version = 4; seen = 5", "version = 4; seen = 3", "together"),
    ("pair 4 5 publish 0xF9400006", "pair 4 5 publish observe", "stale-relay"),
    ("pair 0 1 0xF9000006 observe", "pair 0 1 publish observe", "stale-relay"),
    ("(p.version ≤ p.seen)", "(p.version ≡ p.seen)", "batch"),
    ("h.source ≡ h.store", "h.source ≡ h.source", "forward"),
    ("rank h.source < rank h.load", "rank h.load < rank h.source", "forward"),
    ("seen < version → rank r < rank w", "seen < version → rank w < rank r", "fresh"),
    ("pair 3 4 publish observe", "pair 3 4 0xF9000006 observe", "mixed"),
    ("pair 3 4 publish observe", "pair 3 4 publish 0xF9400006", "mixed"),
    ("pair 5 6 0xF9000006 observe", "pair 5 6 0xF9000006 0xF9400006", "mixed"),
]:
    if model.count(old) != 1:
        raise ValueError(old)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        (path / "antt-project.json").write_text(json.dumps(project))
        src = path / "src"
        src.mkdir()
        (src / "Lib.antt").write_text(model.replace(old, new))
        proc = subprocess.run(cmd + [src], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if proc.returncode != 1 or f"in `{name}`" not in proc.stdout:
            raise ValueError((name, new, proc.stdout[:500]))
        print("Rejected", new, "in", name)
