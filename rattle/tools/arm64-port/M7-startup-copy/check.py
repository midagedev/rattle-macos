#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check an existing portable signed entry without altering retained files."""
import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from input_copy import HERE, stage

HELPER = HERE.parent / "M7-startup-helper"
sys.path[:0] = [str(HELPER), str(HERE.parent / "M7-startup-policy"), str(HERE.parent / "M7-startup-prefix"), str(HERE.parent / "M7-symbols")]
from policy import stage as stage_policy, supports
from launch import supports as suffix
from symbols import symbols
from prefix import stage as stage_prefix, supports as prefix


def verify(project, negative):
    data = (project / "src/Image.antt").read_text().split("pages = ")[1]
    binary = bytes(x for page in ast.literal_eval(data) for x in page)
    report = json.loads((project / "report.json").read_text())
    if hashlib.sha256(binary).hexdigest() != report["executable_sha256"]:
        raise ValueError("image differs from the retained report")
    if not suffix(binary, symbols) or not prefix(binary, symbols) or not supports(binary, symbols):
        raise ValueError("unsupported helper")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        src = root / "src"
        shutil.copyfile(project / "antt-project.json", root / "antt-project.json")
        shutil.copytree(project / "src", src)
        lib = src / "Lib.antt"
        text = lib.read_text()
        if "pub mod StartupHelper" not in text.splitlines():
            text = text.replace("pub mod Startup\n", "pub mod Startup\npub mod StartupHelper\n")
            shutil.copyfile(HELPER / "StartupHelper.antt", src / "StartupHelper.antt")
        if "pub mod StartupPrefix" not in text.splitlines():
            text = stage_prefix(src, text)
        if "pub mod StartupPolicy" not in text.splitlines():
            text = stage_policy(src, text)
        if "pub mod StartupCopy" not in text.splitlines():
            text = stage(src, text)
        lib.write_text(text)
        cases = (HERE / "Cases.antt").read_text()
        if not negative:
            cases = cases.split("-- Negative controls")[0]
        module = src / "StartupCopy.antt"
        module.write_text(module.read_text() + "\n" + cases)
        expected = set(re.findall(r"^pub (bad-[a-z0-9-]+) :", cases, re.M))
        result = subprocess.run([os.environ.get("ANTT", "antt"), "check", "--no-cache", "-j", "1",
                                 "--no-advice", "src/StartupCopy.antt"], cwd=root, text=True,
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
