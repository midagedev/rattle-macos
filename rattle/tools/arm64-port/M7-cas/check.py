# SPDX-License-Identifier: Apache-2.0
"""Run the CAS proof and require eight broken versions to be rejected."""
import json
import os
import re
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
        ("0xC8F0FC03", "0xC8F07C03", "fields"),
        ("observed = old", "observed = next", "returned"),
        ("(store 8 m a next)", "(store 4 m a next)", "success"),
        ("next) m }", "next) (store 8 m a next) }", "failure"),
        ("attempt m a previous.observed", "attempt m a 0", "stable_retry"),
        ("(inc guess)\n\nabbrev", "guess\n\nabbrev", "stable_retry"),
        ("ordered bits payload", "ordered 0xC8B0FC03 payload", "acquire_miss"),
        ("published bits payload", "published 0xC8F07C03 payload", "release_win"),
    ]:
        if model.count(old) != 1:
            raise SystemExit("review mutation: " + old)
        (root / "src/Lib.antt").write_text(model.replace(old, new))
        run = subprocess.run(command, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if run.returncode != 1 or f"in `{expected}`" not in run.stdout:
            raise SystemExit(f"expected rejection in {expected}: {run.stdout[:600]}")
        print("Rejected mutation in", expected)

    exe = root / "probe"
    subprocess.run(["clang", "-arch", "arm64", "-mcpu=apple-m1", "-O2", "-Wall",
                    "-Werror", "probe.c", "probe.S", "-o", exe], check=True)
    word, count, retries, changed = subprocess.check_output([exe], text=True, timeout=10).split()
    expected, = re.findall(r"^bits = (0x[0-9A-F]+)$", model, re.M)
    if int(word, 16) != int(expected, 16) or (count, retries, changed) != ("216", "12", "30"):
        raise ValueError(f"unexpected CASAL word or probe count: {word} {count}")
    print(f"Matched {expected}, {count} CASAL cases, {retries} increments, {changed} interventions passed")
