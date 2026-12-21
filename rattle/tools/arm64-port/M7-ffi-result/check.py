# SPDX-License-Identifier: Apache-2.0
"""Run the result proof and require four broken versions to be rejected."""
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
        ("word (modulus - err)", "err (modulus - err)", "success"),
        ("word (modulus - err)", "word err", "failure"),
        ("modulus - 4095", "modulus - 4094", "failure"),
        ("0 < err → err ≤ 4095 →\n    let", "0 ≤ err → err ≤ 4095 →\n    let", "failure"),
    ]:
        if model.count(old) != 1:
            raise SystemExit("review mutation: " + old)
        (root / "src/Lib.antt").write_text(model.replace(old, new))
        run = subprocess.run(command, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if run.returncode != 1 or f"in `{expected}`" not in run.stdout:
            raise SystemExit(f"expected rejection in {expected}: {run.stdout[:600]}")
        print("Rejected mutation in", expected)

    exe = root / "probe"
    subprocess.run(["clang", "-arch", "arm64", "-O2", "-Wall", "-Werror", "probe.c",
                    "-o", exe], check=True)
    rows = subprocess.check_output([exe], text=True, timeout=15).splitlines()
    if not rows:
        raise ValueError("no errno observations")
    checks = [model.replace("use ◌≡◌", "use refl, ◌≡◌")]
    for index, line in enumerate(rows, 1):
        darwin, linux, word = map(int, line.split())
        if darwin != index:
            raise ValueError("missing Darwin errno")
        checks.append(f"""
pub observed-{index} : answer (modulus - 1) {linux} ≡ {word}
observed-{index} = refl
""")
    (root / "src/Lib.antt").write_text("".join(checks))
    subprocess.run(command, cwd=root, check=True)
    print(f"Matched {len(rows)} errno results and tested EBADF, EAGAIN, data and EOF")
