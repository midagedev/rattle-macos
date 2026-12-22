# SPDX-License-Identifier: Apache-2.0
"""Check signed guard flags, then challenge the proofs in a private copy."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

here = Path(__file__).resolve().parent
cfg = json.loads((here / "antt-project.json").read_text())
cfg["mounts"] = {k: str((here / v).resolve()) for k, v in cfg["mounts"].items()}
source = (here / "src/Lib.antt").read_text()
cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", "src"]
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root / "antt-project.json").write_text(json.dumps(cfg))
    path = root / "src/Lib.antt"
    path.parent.mkdir()
    path.write_text(source)
    subprocess.run(cmd, cwd=root, check=True)
    for old, new, theorem in [
        ("ge x y = test Ge", "ge x y = test Lt", "compare"),
        ("(test Ne x y", "(test Eq x y", "equality"),
        ("(test Hi x y", "(test Hs x y", "unsigned-order"),
        ("(test Gt x y", "(test Hi x y", "signed-order"),
        ("limit + 112", "limit + 111", "guard"),
        ("x - y)) (overflow x y)", "x - y)) false", "signed-ge"),
        ("ltb (rank x + 2 ^ 63)", "leb (rank x + 2 ^ 63)", "signed-overflow"),
        ("abbrev pub sign : ℕ → Bool\nsign x = leb (2 ^ 63)", "abbrev pub sign : ℕ → Bool\nsign x = leb (2 ^ 62)", "flags"),
        ("short-test Hi x y", "short-test Hs x y", "short-unsigned-order"),
        ("short-test Gt x y", "short-test Hi x y", "short-signed-order"),
        ("short-sign x = leb (2 ^ 31)", "short-sign x = leb (2 ^ 30)", "short-signed-order"),
        ("≡ diff x (2 ^ 64 - n)", "≡ diff x (2 ^ 64 - n - 1)", "negative-operand"),
        ("≡ overflow x (2 ^ 64 - n)", "≡ overflow x n", "negative-operand"),
        ("≡ short-overflow x (2 ^ 32 - n)", "≡ short-overflow x n", "short-negative-operand"),
    ]:
        if source.count(old) != 1:
            raise ValueError(old)
        path.write_text(source.replace(old, new))
        run = subprocess.run(cmd, cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if run.returncode != 1 or f"in `{theorem}`" not in run.stdout:
            raise ValueError(run.stdout[:600])
        print(f"Rejected {new}", flush=True)
