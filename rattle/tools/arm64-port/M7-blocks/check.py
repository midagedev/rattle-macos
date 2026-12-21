# SPDX-License-Identifier: Apache-2.0
"""Check the finite path simulation and eight deliberately faulty variants."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

here = Path(__file__).resolve().parent
steps = here.parent / "M7-mir-edge"
config = json.loads((steps / "antt-project.json").read_text())
config["name"] = "Blocks"
config["mounts"]["MirEdge"] = "."
config["mounts"] = {k: str((steps / v).resolve()) for k, v in config["mounts"].items()}
with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    (folder / "antt-project.json").write_text(json.dumps(config))
    src = folder / "src"
    src.mkdir()
    body = (here/"Lib.antt").read_text()
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", src]
    path = src/"Lib.antt"
    path.write_text(body)
    subprocess.run(cmd, check=True)
    for old, new, proof in [
        ("difference b.dst s.pc", "difference s.pc b.dst", "simulate"),
        ("b.site + 4", "b.site + 8", "simulate"),
        ("λ t. run t bs", "λ t. run s bs", "simulate"),
        ("loop (pos 0) false", "loop (pos 0) true", "witness"),
        ("op = ge; cc = Hs", "op = ge; cc = Lt", "witness"),
        ("bind (image s.pc)", "bind (image (s.pc + 4))", "fixed"),
        ("0x5400010B", "0x5400010A", "installed"),
        ("site = 288; dst = 256", "site = 288; dst = cond taken 256 260", "installed"),
    ]:
        if body.count(old) != 1:
            raise ValueError(old)
        path.write_text(body.replace(old, new))
        bad = subprocess.run(cmd, capture_output=True, text=True)
        if bad.returncode != 1 or f"in `{proof}`" not in bad.stdout + bad.stderr:
            raise ValueError((bad.stdout + bad.stderr)[:700])
        if "cond taken 256" in new and "in `witness`" in bad.stdout + bad.stderr:
            raise ValueError("mutated loop must still have the same MIR path")
        print("Rejected", new, flush=True)
