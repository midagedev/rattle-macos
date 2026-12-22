#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build and check six libraries in one signed, executable ARM64 program."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import runpy
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
LEAVES = HERE.parent / "M7-validate-leaf"
BUILD = HERE.parents[1] / "rattle-mac/build.sh"
COUNTS = {"mylib": 8, "wide": 18, "pair": 8, "logical": 12, "compare": 24, "choose": 8}


def fixture(work):
    work.mkdir()
    checks = []
    names = []
    crates = []
    for crate, count in COUNTS.items():
        if crate in ("mylib", "wide", "pair"):
            parent = HERE
            app = "app" if crate == "mylib" else crate + "-app"
        else:
            source = "select" if crate == "choose" else crate
            parent = work / (crate + "-inputs")
            runpy.run_path(str(LEAVES / (source + "_fixture.py")))["fixture"](parent)
            app = "app"
        library = Path(crate) / "src/lib.rt"
        (work / library.parent).mkdir(parents=True)
        shutil.copyfile(parent / library, work / library)
        if (parent / crate / "proofs").is_dir():
            shutil.copytree(parent / crate / "proofs", work / crate / "proofs")
        crates.append(f"{crate} {library} std")
        exports = re.findall(r"^pub fn (\w+)\(", (work / library).read_text(), re.M)
        if len(exports) != count:
            raise ValueError(f"expected {count} {crate} functions, got {exports}")
        # Include at least one existing execution check per supported function.
        # The standalone fixtures exercise further argument combinations.
        caller = (parent / app / "src/main.rt").read_text().splitlines()
        for export in exports:
            name = f"{crate}::{export}"
            line = next(s for s in caller if f"{name}(" in s)
            if " { return " not in line or not line.strip().startswith("if "):
                raise ValueError(f"missing execution check for {name}")
            predicate = line.split(" { return ")[0]
            if predicate not in checks:
                checks.append(predicate)
            names.append(name)
    src = work / "matrix/src"
    src.mkdir(parents=True)
    shutil.copytree(HERE / "app/proofs", work / "matrix/proofs")
    body = [f"{test} {{ return {i}; }}" for i, test in enumerate(checks, start=1)]
    (src / "main.rt").write_text("\n".join([
        "// SPDX-License-Identifier: Apache-2.0", "#![total]", "fn main() -> u8 {", *body, "    0", "}", ""]))
    crates.append(f"matrix matrix/src/main.rt std {' '.join(COUNTS)}")
    (work / "crates").write_text("\n".join(crates) + "\n")
    return names


def check_typed(data, names):
    if {c["name"]: len(c["positions"]) for c in data["crates"]} != COUNTS:
        raise ValueError("incomplete crate coverage")
    full = names + ["matrix::main"]
    prefix = data["object_prefix"]
    if prefix["files"] != len(COUNTS) + 1 or sorted(prefix["functions"]) != sorted(full):
        raise ValueError("object rows differ from the selected libraries and main")
    replay = data["verdict_replay"]
    contracts = sorted(f"Rattle-{crate}-contracts.{name}-contract"
                       for crate, name in (item.split("::") for item in full))
    if (replay["mode"] != "inventory" or replay["contract_bodies"] != contracts
            or replay["quoted_functions"] != data["framed_functions"]):
        raise ValueError("replayed verdict does not cover the matrix")
    required = {"VManyModel", "VManyLayout", "VManySelected", "VFetchSlide", "VCrates", "VTyped"}
    if not required <= data["proof_artifacts"].keys():
        raise ValueError("missing linked object or typed MIR evidence")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path, help="new directory for the build and proofs")
    parser.add_argument("--typed", action="store_true", help="also check the native MIR parser")
    args = parser.parse_args()
    work = args.work.resolve()
    names = fixture(work)
    out = work / "sample"
    command = ["/opt/homebrew/bin/bash", BUILD, work / "crates", "-o", out]
    if args.typed:
        for crate in COUNTS:
            command.extend(["--validate-crate", crate])
    else:
        for name in names:
            command.extend(["--validate-leaf", name])
    subprocess.run(command, check=True)
    report, = (work / "sample.build").glob("validation.*/proof/report.json")
    data = json.loads(report.read_text())
    if (sorted(item["name"] for item in data["functions"]) != sorted(names)
            or data["executable_sha256"] != hashlib.sha256(out.read_bytes()).hexdigest()
            or ("native_decoder" in data) != args.typed):
        raise ValueError("published program and requested checks differ")
    if args.typed:
        check_typed(data, names)
    subprocess.run(["codesign", "--verify", out], check=True)
    subprocess.run([out], timeout=10, check=True)
    print(f"Checked all {len(names)} functions from {len(COUNTS)} libraries in one signed executable")


if __name__ == "__main__":
    main()
