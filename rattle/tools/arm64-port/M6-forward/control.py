# SPDX-License-Identifier: Apache-2.0
"""Build the previous O3 compiler's control in a retained compare-std directory."""
from pathlib import Path
import subprocess
import sys

here = Path(__file__).resolve().parent
runtime = here.parents[2]/"compiler/backend/runtime/darwin"


def control(compiler, work):
    obj = work/"old.o"
    exe = work/"old"
    if obj.exists() or exe.exists():
        raise ValueError("use a fresh comparison directory")
    lines = (work/"rattle.crates").read_text().splitlines()
    roots = [n+"="+",".join(args) for n, *args in (line.split() for line in lines)]
    if len(roots) != 17 or not roots[-1].startswith("compact="):
        raise ValueError("expected the 17-crate assembler")
    subprocess.run([compiler, "build", "--unproved", "--threads", "3", "--target", "aarch64-macos",
                    "--crate-name", "compact", "--output", obj, "--library-crates",
                    "core,os,access,heap,global,alloc,std", "--notes", "-O3", "--whole-program",
                    *roots], stdin=subprocess.DEVNULL, check=True)
    subprocess.run(["cc", "-arch", "arm64", obj, runtime/"shim.c", runtime/"threads.c",
                    "-o", exe], check=True)
    outputs = [subprocess.run([work/name], check=True, capture_output=True, timeout=30)
               for name in ("baseline", "old", "native")]
    if len({(p.stdout, p.stderr) for p in outputs}) != 1:
        raise ValueError("assembler output differs")


if __name__ == "__main__":
    control(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
