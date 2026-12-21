# SPDX-License-Identifier: Apache-2.0
"""Verify the staged graph, compiler source ID, binary and optional MIR control."""
import hashlib
import json
from pathlib import Path
import sys


def inputs(work):
    root = work / "tree/rattle"
    records = {}
    rows = {}
    for row in (work / "tree.crates").read_text().splitlines():
        name, source, *deps = row.split()
        if name in rows or any(dep not in rows for dep in deps):
            raise ValueError(f"duplicate or unsorted crate {name}")
        rows[name] = deps
        if name == "compiler_source":
            continue
        for path in Path(source).parent.rglob("*.rt"):
            rel = str(path.relative_to(root)).removeprefix("build/")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            records.setdefault(name, []).append(f"{digest}  {rel}\n")
    return rows, records


def source_id(records):
    lines = sorted(line for group in records.values() for line in group)
    return hashlib.sha256("".join(lines).encode()).hexdigest()[:16]


def verify(work, control=None):
    rows, records = inputs(work)
    info = dict(line.split(" ", 1) for line in (work / "dist/BUILDINFO").read_text().splitlines())
    if info.get("m6_native_arm64") != "1" or info.get("m6_mir_arm64") != "1":
        raise ValueError("missing M6-native or M6-mir")
    helpers = {"o3_load", "o3_eval"}
    if not helpers <= set(rows["codegen"]):
        raise ValueError("missing native selector dependencies")
    keys = json.loads((work / "last-build.json").read_text())["keys"]
    if keys.keys() != rows.keys():
        raise ValueError("manifest and cached compiler graph differ")
    expected = source_id(records)
    generated = work / "tree/rattle/build/compiler/cli/source-hash/src/lib.rt"
    if info["compiler_source"] != expected or f'b"{expected}"' not in generated.read_text():
        raise ValueError("stale compiler_source")
    binary = (work / "dist/rattle-aarch64-macos").read_bytes()
    if expected.encode() not in binary:
        raise ValueError("compiler lacks staged source ID")
    # Model a stale source list without mutating the build archive.
    for name, modules in {"o3_load": ["lib"], "o3_eval": ["lib"],
                          "codegen": ["adapter", "native", "pack", "select"]}.items():
        for module in modules:
            subset = [line for line in records[name] if not line.endswith(f"/src/{module}.rt\n")]
            if source_id({**records, name: subset}) == expected:
                raise ValueError(f"source ID insensitive to {name}/{module}")
    if control:
        other = json.loads((control / "last-build.json").read_text())["keys"]
        if helpers.intersection(other) or "m6_mir_arm64 1" not in (control / "dist/BUILDINFO").read_text().splitlines():
            raise ValueError("expected a MIR-only control")
        for name in ("compiler_source", "codegen", "rattle"):
            if keys[name] == other[name]:
                raise ValueError(f"reused {name} from MIR-only build")
    print(f"Checked {len(rows)} crates and source ID {expected} in the archived compiler")


if __name__ == "__main__":
    verify(*(Path(arg).resolve() for arg in sys.argv[1:]))
