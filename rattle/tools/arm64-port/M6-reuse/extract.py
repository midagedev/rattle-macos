# SPDX-License-Identifier: Apache-2.0
"""Emit MIR only from a retained compact.build plan and its cached interfaces."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def extract(build, output):
    meta = json.loads((build/"last-build.json").read_text())
    compiler = Path(meta["stage1"])
    if digest(compiler) != meta["stage1_sha256"]:
        raise ValueError("compiler changed")
    roots = (build/"rattle.crates").read_text().splitlines()
    files = [Path(x) for x in (build/"link.objects").read_text().splitlines()]
    cache = {f.stem: f.with_suffix(".interface") for f in files}
    if len(roots) != 17 or set(cache) != {row.split()[0] for row in roots}:
        raise ValueError("expected the retained 17-crate workload")
    output.mkdir(parents=True)
    record = {"compiler": meta["stage1_sha256"], "files": {}}
    for row in reversed(roots):
        name, source, *deps = row.split()
        target = output/(name+".mir")
        cmd = [compiler, "mir", "--threads", "1", "--target", "aarch64-macos",
               "--library-crates", "core,os,access,heap,global,alloc,std",
               "--crate-name", name, "--output", target]
        for dep in deps:
            cmd.extend(["--interface", cache[dep], "--codegen-interface", cache[dep].with_suffix(".codegen-interface")])
        subprocess.run([*cmd, source], cwd=output, check=True)
        record["files"][name] = {"mir": digest(target), "interface": digest(cache[name]),
                                 "root": digest(Path(source)), "deps": deps}
        print(name, target.stat().st_size, flush=True)
    (output/"manifest.json").write_text(json.dumps(record, indent=2)+"\n")


if __name__ == "__main__":
    extract(*(Path(arg).resolve() for arg in sys.argv[1:]))
