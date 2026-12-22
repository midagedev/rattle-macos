#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Recheck the optional helper composition on a staged portable entry."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

from launch import HERE, stage, supports

sys.path.insert(0, str(HERE.parent / "M7-symbols"))
from symbols import symbols


def verify(project, negative):
    report = json.loads((project / "report.json").read_text())
    top = report["entry"]
    pages = (project / "src/Image.antt").read_text().split("pages = ")[1]
    data = bytes(b for page in ast.literal_eval(pages) for b in page)
    if hashlib.sha256(data).hexdigest() != report["executable_sha256"] or not supports(data, symbols):
        raise ValueError("expected a supported retained image")
    if negative:
        pos = symbols(data)["_rattle_darwin_start"][0] - struct.unpack_from("<Q", data, 128)[0]
        for off in (0x18c, 0x350, 0x390, 0x410):
            broken = bytearray(data)
            broken[pos + off] ^= 1
            if supports(broken, symbols):
                raise ValueError(f"selector accepted a changed word at {off:#x}")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / "src"
        shutil.copyfile(project / "antt-project.json", root / "antt-project.json")
        shutil.copytree(project / "src", src)
        lib = src / "Lib.antt"
        cases = (HERE / "LaunchCases.antt").read_text()
        if not negative:
            cases = cases.split("-- Negative controls")[0]
        text = lib.read_text()
        if "pub mod StartupHelper" not in text.splitlines():
            text = stage(src, text, top)
        elif not all(token in text for token in ("pub through-helper :", "pub through-error :")):
            raise ValueError("incomplete helper composition in the retained library")
        cases = cases.replace("RETURN_BYTE", str(top["result"])).replace("WRONG_BYTE", str(top["result"] ^ 1))
        lib.write_text(text + "\n" + cases)
        expected = set(re.findall(r"^pub (bad-[a-z-]+) :", cases, re.M))
        result = subprocess.run(
            [os.environ.get("ANTT", "antt"), "check", "--no-cache", "-j", "1",
             "--no-advice", "src/Lib.antt"], cwd=root, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        errors = set(re.findall(r"in `(bad-[a-z-]+)`", result.stdout))
        if (result.returncode != int(bool(expected)) or errors != expected
                or "not accepted:" in result.stdout or "DependsOnUnadmitted" in result.stdout
                or f"{len(expected)} rejected, 0 with holes" not in result.stdout):
            raise RuntimeError(result.stdout)
        print(result.stdout.splitlines()[-1].split(";")[0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--negative", action="store_true")
    args = parser.parse_args()
    verify(args.project, args.negative)
