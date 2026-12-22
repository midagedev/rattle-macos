#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check one retained portable entry project and optionally run its signed application."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import shutil
import signal
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def run_native(project, binary):
    data = binary.read_bytes()
    report = json.loads((project / "report.json").read_text())
    pages = (project / "src/Image.antt").read_text().split("pages = ")[1]
    if (data != bytes(b for page in ast.literal_eval(pages) for b in page)
            or hashlib.sha256(data).hexdigest() != report["executable_sha256"]):
        raise ValueError("expected the exact retained image")
    subprocess.run(["codesign", "--verify", binary], check=True)
    answer = report["entry"]["result"]
    for setting in ("0", "16384", "28672", "28673", "8388608", "1099511627777"):
        run = subprocess.run([binary], capture_output=True, timeout=15,
                             env={**os.environ, "RATTLE_STACK_BYTES": setting})
        if setting == "1099511627777":
            if run.returncode != -signal.SIGTRAP or b"RATTLE_STACK_BYTES" not in run.stderr:
                raise ValueError((setting, run.returncode, run.stderr))
        elif run.returncode != answer:
            raise ValueError((setting, run.returncode, run.stderr))
    print(f"{binary.name}: five normal returns ({answer}), invalid size trapped", flush=True)


def verify(project, negative):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        shutil.copyfile(project / "antt-project.json", root / "antt-project.json")
        src = root / "src"
        shutil.copytree(project / "src", src)
        shutil.copyfile(HERE / "StartupHelper.antt", src / "StartupHelper.antt")
        lib = src / "Lib.antt"
        lines = lib.read_text().splitlines()
        if "pub mod StartupHelper" not in lines:
            lines.insert(lines.index("pub mod Startup") + 1, "pub mod StartupHelper")
        lines.insert(lines.index("pub mod StartupHelper") + 1, "pub mod Cases")
        lib.write_text("\n".join(lines) + "\n")
        cases = (HERE / "Cases.antt").read_text()
        if not negative:
            cases = cases.split("-- Negative controls")[0]
        (src / "Cases.antt").write_text(cases)
        expected = set(re.findall(r"^pub (bad-[a-z-]+) :", cases, re.M))
        result = subprocess.run(
            [os.environ.get("ANTT", "antt"), "check", "--no-cache", "-j", "1",
             "--no-advice", "src/Cases.antt"], cwd=root, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        errors = set(re.findall(r"in `(bad-[a-z-]+)`", result.stdout))
        if (result.returncode != int(bool(expected)) or errors != expected
                or "imported module has errors" in result.stdout or "DependsOnUnadmitted" in result.stdout
                or f"{len(expected)} rejected, 0 with holes" not in result.stdout):
            raise RuntimeError(result.stdout)
        print(result.stdout.splitlines()[-1].split(";")[0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--native", type=Path, help="also run this trusted signed application")
    parser.add_argument("--negative", action="store_true")
    args = parser.parse_args()
    if args.native:
        resource.setrlimit(resource.RLIMIT_CORE, (0, resource.getrlimit(resource.RLIMIT_CORE)[1]))
        run_native(args.project, args.native.resolve())
    verify(args.project, args.negative)
