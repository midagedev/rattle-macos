# SPDX-License-Identifier: Apache-2.0
"""Run the Mid selector's ARM64 object through both Mach-O linkers."""
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
build = here.parents[1] / "rattle-mac/build.sh"
sys.path.insert(0, str(here.parent / "M7-writes"))
from measure import section

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    host = root / "host"
    subprocess.run(["bash", build, here / "crates", "-o", host], check=True)
    lengths = [2, 4] * 18 + [6, 4, 7, 4, 6, 4, 7, 5, 12, 7]
    names = [f"leaf{i}" for i in range(len(lengths))]
    declarations = [f"extern U {name}(U, U);" for name in names]
    (root / "leaves.h").write_text("\n".join(declarations) +
        "\nstatic U (*const leaves[])(U,U) = {" + ",".join(names) + "};\n")
    subprocess.run(["clang", "-Wall", "-Werror", "-arch", "arm64", "-I.", "-c",
                    here / "oracle.c", "-o", "oracle.o"], cwd=root, check=True)
    lines = iter(subprocess.check_output([host], cwd=root, text=True).splitlines())
    obj = root / "leaves.o"
    code = section(obj.read_bytes())
    symbols = subprocess.check_output(["nm", "-gU", obj], text=True)
    offsets = {name: int(addr, 16) for addr, name in
               re.findall(r"^([0-9a-fA-F]+) T _(\w+)$", symbols, re.M)}
    if set(offsets) != set(names) | {"main"}:
        raise ValueError(f"unexpected exported text symbols {symbols}")
    reloc = subprocess.check_output(["otool", "-rv", obj], text=True)
    sites = re.findall(r"^([0-9a-fA-F]+)\s+True\s+long\s+True\s+BR26\s+False\s+_run_checks$",
                       reloc, re.M)
    if [int(site, 16) for site in sites] != [offsets["main"]] or struct.unpack_from(
            "<I", code, offsets["main"]) != (0x14000000,):
        raise ValueError(f"missing entry tail branch to C oracle {reloc}")
    cases = []
    for i, length in enumerate(lengths):
        tag, *words = next(lines).split()
        expected = struct.pack(f"<{length}I", *map(int, words))
        at = offsets[names[i]]
        if tag != "words" or code[at:at + len(expected)] != expected:
            raise ValueError(f"unexpected leaf {i}")
        if i >= 36 and i % 2:
            op = ["Mul64", "Add32", "Shl64", "Sar32", "Xor64"][(i - 36) // 2]
            print(f"{op} before {lengths[i - 1]} words, folded {length} words")
        for _ in range(100):
            x, y, z = map(int, next(lines).split())
            cases.append(f"{i} {x} {y} {z}\n")
    if next(lines, None) is not None:
        raise ValueError("unexpected extra output")
    subprocess.run(["clang", "-arch", "arm64", obj, "oracle.o", "-o", "native"],
                   cwd=root, check=True)
    (root / "self-linked").chmod(0o755)
    for exe in ("native", "self-linked"):
        subprocess.run(["codesign", "--verify", root / exe], check=True)
        subprocess.run([root / exe], input="".join(cases), text=True, check=True)
        print(f"{exe} passed 46 Mach-O leaves, 4600 baseline comparisons")
    print("17 Mid refusals passed")
