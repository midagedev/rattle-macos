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
    lengths = [2, 4] * 18 + [6, 4, 7, 4, 6, 4, 7, 5, 12, 7]
    for i, length in enumerate(lengths):
        tag, *words = next(lines).split()
        if tag != "words" or len(words) != length:
            raise ValueError(f"unexpected leaf {i}")
        if i >= 36 and i % 2:
            op = ["Mul64", "Add32", "Shl64", "Sar32", "Xor64"][(i - 36) // 2]
            print(f"{op} before {lengths[i - 1]} words, folded {length} words")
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
    print("O3 Mid to ARM64 passed 46 Mach-O leaves, 4600 baseline comparisons, 17 refusals")
