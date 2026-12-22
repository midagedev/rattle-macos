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
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from policy import HERE, blocks, stage, supports

HELPER = HERE.parent / "M7-startup-helper"
sys.path[:0] = [str(HELPER), str(HERE.parent / "M7-startup-prefix"), str(HERE.parent / "M7-symbols")]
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
    if negative:
        pc = symbols(binary)["_rattle_darwin_start"][0] - struct.unpack_from("<Q", binary, 128)[0]
        for offset in (0xf0, 0x10c, 0x128, 0x1d4, 0x210, 0x230, 0x2f4, 0x38c, 0x424):
            altered = bytearray(binary)
            altered[pc+offset] ^= 1
            if supports(altered, symbols):
                raise ValueError(f"selector accepted change at offset {offset}")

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
            text = stage(src, text)
        lib.write_text(text)
        cases = (HERE / "Cases.antt").read_text()
        if negative:
            for i, (offset, words) in enumerate(blocks()):
                words[(15, 4, 9, 6)[i]] ^= 32
                cases += (f"\npub bad-code-{i} : Block 0 {offset} {len(words)} [ {str(words)[1:-1]} ]\n"
                          f"bad-code-{i} = (span (helper + {offset}) {len(words)} 0 "
                          "omega omega refl refl omega, refl)\n")
        else:
            cases = cases.split("-- Negative controls")[0]
        module = src / "StartupPolicy.antt"
        module.write_text(module.read_text() + "\n" + cases)
        expected = set(re.findall(r"^pub (bad-[a-z0-9-]+) :", cases, re.M))
        result = subprocess.run([os.environ.get("ANTT", "antt"), "check", "--no-cache", "-j", "1",
                                 "--no-advice", "src/StartupPolicy.antt"], cwd=root, text=True,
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
