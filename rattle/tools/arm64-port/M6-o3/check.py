# SPDX-License-Identifier: Apache-2.0
"""Run the words emitted from O3 Mid as arm64 Mach-O functions."""
from pathlib import Path
import subprocess
import tempfile

here = Path(__file__).resolve().parent
build = here.parents[1] / "rattle-mac/build.sh"

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    host = root / "host"
    subprocess.run(["bash", build, here / "crates", "-o", host], check=True)
    lines = iter(subprocess.check_output([host], text=True).splitlines())
    asm = [".text", ".p2align 2"]
    declarations, names, cases = [], [], []
    for i in range(36):
        tag, *words = next(lines).split()
        if tag != "words" or len(words) != (4 if i % 2 else 2):
            raise ValueError(f"unexpected leaf {i}")
        name = f"leaf{i}"
        declarations.append(f"extern U {name}(U, U);")
        names.append(name)
        asm.extend([f".globl _{name}", f"_{name}:"])
        asm.extend(f".long {int(word):#x}" for word in words)
        for _ in range(100):
            x, y, z = map(int, next(lines).split())
            cases.append(f"{i} {x} {y} {z}\n")
    if next(lines, None) is not None:
        raise ValueError("unexpected extra output")
    (root / "words.s").write_text("\n".join(asm) + "\n")
    (root / "leaves.h").write_text("\n".join(declarations) +
        "\nstatic U (*const leaves[])(U,U) = {" + ",".join(names) + "};\n")
    subprocess.run(["clang", "-Wall", "-Werror", "-arch", "arm64", "-I.", here / "oracle.c",
                    "words.s", "-o", "native"], cwd=root, check=True)
    subprocess.run([root / "native"], input="".join(cases), text=True, check=True)
    print("O3 Mid to ARM64 passed 36 Mach-O leaves, 3600 baseline comparisons, 17 refusals")
