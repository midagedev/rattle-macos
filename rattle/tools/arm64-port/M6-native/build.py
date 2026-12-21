# SPDX-License-Identifier: Apache-2.0
"""Build the experimental compiler against an existing M6-mir staging archive."""
from pathlib import Path
import json
import subprocess
import sys

here = Path(__file__).resolve().parent
base, work, cache, compiler = map(lambda s: Path(s).resolve(), sys.argv[1:])
if work == base or base in work.parents:
    raise SystemExit("use a separate scratch directory")
work.mkdir()
subprocess.run(["cp", "-R", base/"tree", work/"tree"], check=True)
root = work/"tree/rattle"
rows = []
for line in (base/"tree.crates").read_text().splitlines():
    name, path, *deps = line.split()
    prefix, relative = path.rsplit("/tree/rattle/", 1)
    if Path(prefix).resolve() != base or ".." in Path(relative).parts:
        raise ValueError(path)
    rows.append(" ".join([name, str(root/relative), *deps]))
(work/"tree.crates").write_text("\n".join(rows) + "\n")
subprocess.run([sys.executable, here/"enable.py", work], check=True)
store = cache/"store"
subprocess.run([sys.executable, root/"tools/arm64-port/W6.3/selfbuild.py", "build",
                "--rattle", root, "--crates", work/"tree.crates", "--stage1", compiler,
                "--store", store, "--compile-target", "aarch64-macos", "--jobs", "3",
                "--link"], check=True)
obj = json.loads((store/"last-build.json").read_text())["linked"]
image, = [Path(a) for a in (base/"cc.cmd").read_text().split() if a.endswith("/librattle_image.a")]
subprocess.run(["cc", "-arch", "arm64", "-mmacosx-version-min=13.0", "-o", work/"rattle",
                obj, base/"out/shim.o", base/"out/threads.o", image, "-liconv", "-lc", "-lm",
                "-Wl,-dead_strip", "-Wl,-S"], check=True)
