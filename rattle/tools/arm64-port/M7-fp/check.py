# SPDX-License-Identifier: Apache-2.0
"""Check scalar FMOV as bit transfers. No Python or C float conversion."""
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "M7-writes"))
from measure import section

project = json.loads((here / "antt-project.json").read_text())
project["mounts"] = {k: str((here / v).resolve()) for k, v in project["mounts"].items()}
model = (here / "src/Lib.antt").read_text()

# Fixed registers match Quick's scalar-test fixture.
cases = [(0, 1, 0, 6), (0, 0, 3, 0), (1, 1, 0, 6), (1, 0, 3, 0)]
words = [0x1E2700C0, 0x1E260003, 0x9E6700C0, 0x9E660003]
if len(sys.argv) > 2:
    raise SystemExit("usage: check.py [scalar-test-quick.o]")
if len(sys.argv) == 2:
    obj = Path(sys.argv[1])
    text = section(obj.read_bytes())
    symbols = subprocess.check_output(["nm", "-n", obj], text=True)
    for i, (name, offset) in enumerate([("main", 32), ("main", 0x4BC), ("main", 0x9C), ("bits", 0)]):
        start, = re.findall(r"^([0-9a-f]+) [tT] app::" + name + "$", symbols, re.M)
        if struct.unpack_from("<I", text, int(start, 16) + offset)[0] != words[i]:
            raise ValueError(f"unexpected FMOV at {name}+{offset:#x}")
    print("Matched all four Quick scalar-test FMOV words", flush=True)

for i, ((s, f, d, n), w) in enumerate(zip(cases, words)):
    model += f"""
pub emitted-{i} : 0x{w:08X} ≡ raw {s} {f} {d} {n}
emitted-{i} = refl
"""
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root / "antt-project.json").write_text(json.dumps(project))
    src = root / "src"
    src.mkdir()
    path = src / "Lib.antt"
    cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-cache", src]
    path.write_text(model)
    subprocess.run(cmd, check=True)
    for old, new, theorem in [
        ("width * 2 ^ 22", "width * 2 ^ 23", "bases"),
        ("w / 32 % 32", "w / 64 % 32", "fields"),
        ("ins.1 1) g v", "ins.1 1) v g", "s-to-w"),
        ("(2 ^ 64) (2 ^ 32)", "(2 ^ 63) (2 ^ 32)", "d-to-x"),
    ]:
        if model.count(old) != 1:
            raise ValueError(old)
        path.write_text(model.replace(old, new))
        run = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if run.returncode != 1 or f"in `{theorem}`" not in run.stdout:
            raise ValueError(run.stdout[:500])
        print("Rejected", new)

    source = root / "probe.s"
    probe = root / "probe"
    instructions, expected = [], []
    for i, (general, scalar) in enumerate([("w", "s"), ("x", "d")]):
        for r in range(31):
            for q in range(32):
                instructions.extend([f"fmov {scalar}{q}, {general}{r}", f"fmov {general}{r}, {scalar}{q}"])
                expected.extend([words[i*2] - 6*32 + r*32 + q, words[i*2+1] - 3 + q*32 + r])
    oracle = root / "oracle.o"
    source.write_text(".text\n" + "\n".join(instructions) + "\n")
    subprocess.run(["clang", "-arch", "arm64", "-c", source, "-o", oracle], check=True)
    if section(oracle.read_bytes()) != struct.pack(f"<{len(expected)}I", *expected):
        raise ValueError("FMOV encoding differs from clang")
    print(f"Matched {len(expected)} clang FMOV encodings")

    assembly = ".text\n"
    for i, width in enumerate((32, 64)):
        assembly += f"""
.globl _move{width}
_move{width}:
    mov x6, x0
    movi v0.16b, #255
    .long {hex(words[2*i])}
    str q0, [x1]
    mov x3, #-1
    .long {hex(words[2*i+1])}
    mov x0, x3
    ret
"""
    source.write_text(assembly)
    subprocess.run(["clang", "-arch", "arm64", source, here / "probe.c", "-o", probe], check=True)
    subprocess.run([probe], check=True, timeout=10)
    print("Both FMOV widths passed 65553 bit patterns each")
