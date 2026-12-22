#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check single-memory Darwin launch on an existing signed portable entry."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from saves import HERE, stage

sys.path[:0] = [str(HERE.parent / name) for name in (
    "M7-startup-helper", "M7-startup-prefix", "M7-startup-policy",
    "M7-startup-copy", "M7-startup-live", "M7-symbols")]
import launch
import live
import prefix
import policy
import input_copy
import input_settings
from symbols import symbols


def verify(project, negative):
    report = json.loads((project / "report.json").read_text())
    top = report["entry"]
    data = (project / "src/Image.antt").read_text().split("pages = ")[1]
    binary = bytes(x for page in ast.literal_eval(data) for x in page)
    if hashlib.sha256(binary).hexdigest() != report["executable_sha256"]:
        raise ValueError("image differs from the retained report")
    if not all(mod.supports(binary, symbols) for mod in (launch, prefix, policy)):
        raise ValueError("unsupported helper layout")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        src = root / "src"
        shutil.copyfile(project / "antt-project.json", root / "antt-project.json")
        shutil.copytree(project / "src", src)
        lib = src / "Lib.antt"
        text = lib.read_text()
        for name, mod in (("Helper", launch), ("Prefix", prefix), ("Policy", policy),
                          ("Copy", input_copy), ("Settings", input_settings)):
            if f"pub mod Startup{name}" not in text.splitlines():
                text = mod.stage(src, text, top) if mod is launch else mod.stage(src, text)
        if "pub mod StartupLive" not in text.splitlines():
            text = live.stage(src, text, top)
        if "pub mod StartupSaves" not in text.splitlines():
            text = stage(src, text, top)
        text = text.replace("pub mod StartupSaves\n", "pub mod StartupSaves\nfrom DarwinMemory use roundtrip as recover-save\n")
        cases = (HERE / "Cases.antt").read_text()
        if not negative:
            cases = cases.split("-- Negative controls")[0]
        lib.write_text(text + "\n" + cases)
        expected = set(re.findall(r"^pub (bad-[a-z0-9-]+) :", cases, re.M))
        result = subprocess.run([os.environ.get("ANTT", "antt"), "check", "--no-cache", "-j", "1",
                                 "--no-advice", "src/Lib.antt"], cwd=root, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        seen = set(re.findall(r"in `(bad-[a-z0-9-]+)`", result.stdout))
        if (result.returncode != int(bool(expected)) or seen != expected or "not accepted:" in result.stdout
                or "DependsOnUnadmitted" in result.stdout
                or f"{len(expected)} rejected, 0 with holes" not in result.stdout):
            raise RuntimeError(result.stdout)
        print(result.stdout.splitlines()[-1].split(";")[0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--negative", action="store_true")
    args = parser.parse_args()
    verify(args.project, args.negative)
