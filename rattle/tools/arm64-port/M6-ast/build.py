# SPDX-License-Identifier: Apache-2.0
from pathlib import Path
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
root = here.parents[2]
runtime = root / "compiler/backend/runtime/darwin"
with tempfile.TemporaryDirectory() as folder:
    work = Path(folder)
    subprocess.run([sys.executable, root / "tools/rattle-mac/crates.py", "plan",
                    here / "test.crates", root / "library", work], check=True)
    lines = (work / "rattle.crates").read_text().splitlines()
    roots = [name+"="+",".join(rest) for name, *rest in (line.split() for line in lines)]
    obj = work / "probe.o"
    subprocess.run([sys.argv[1], "build", "--unproved", "--threads", "3", "--target",
                    "aarch64-macos", "--crate-name", "ast_probe", "--output", obj,
                    "--library-crates", "core,os,access,heap,global,alloc,std",
                    "--baseline", *roots], check=True)
    subprocess.run(["cc", "-arch", "arm64", obj, runtime / "shim.c", runtime / "threads.c",
                    "-o", sys.argv[2]], check=True)
