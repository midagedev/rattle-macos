# SPDX-License-Identifier: Apache-2.0
"""Build the retained 17-crate assembler directly as a signed O3 executable."""
import os
from pathlib import Path
import re
import subprocess
import sys

here = Path(__file__).resolve().parent
runtime = here.parents[2]/"compiler/backend/runtime/darwin"
sys.path.insert(0, str(here.parent/"M7-writes"))
from assembler import diagnostics


def run(compiler, work):
    lines = (work/"rattle.crates").read_text().splitlines()
    roots = [n+"="+",".join(args) for n, *args in (line.split() for line in lines)]
    if len(roots) != 17 or not roots[-1].startswith("compact="):
        raise ValueError("expected 17 crates and compact entry")
    exe = work/"direct"
    if exe.exists():
        raise ValueError("direct executable already exists")
    flags = []
    for name in ("shim", "threads"):
        obj = work/(name+"-direct.o")
        subprocess.run(["cc", "-arch", "arm64", "-O2", "-c", runtime/(name+".c"), "-o", obj], check=True)
        flags.extend(["--native-object", obj])
    with (work/"direct.log").open("w") as log:
        subprocess.run([compiler, "build", "--unproved", "--threads", "3", "--target", "aarch64-macos",
                        "--crate-name", "compact", "--output", exe, "--library-crates",
                        "core,os,access,heap,global,alloc,std", "--notes", "-O3", "--whole-program",
                        "--executable", *flags, *roots], stderr=log, stdin=subprocess.DEVNULL,
                       env={**os.environ, "RATTLE_NATIVE_TRACE": "1"}, check=True)
    notes = (work/"direct.log").read_text()
    count, = re.findall(r"native selection, (\d+) optimized machine functions", notes)
    diagnostics(notes, int(count))
    def decisions(text):
        return sorted(line for line in text.splitlines() if line.startswith(("native-arm64 ", "native-local ")))
    if not decisions(notes) or decisions(notes) != decisions((work/"native.log").read_text()):
        raise ValueError("selection differs from object build")
    subprocess.run(["codesign", "--verify", "--strict", exe], check=True)
    if subprocess.check_output(["lipo", "-archs", exe], text=True).strip() != "arm64":
        raise ValueError("wrong executable target")
    results = [subprocess.run([work/m], capture_output=True, check=True, timeout=30)
               for m in ("baseline", "native", "direct")]
    if len({(r.stdout, r.stderr) for r in results}) != 1:
        raise ValueError("different output")
    print("Signed ARM64 O3 assembler matched Apple-linked O3 and baseline")


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
