# SPDX-License-Identifier: Apache-2.0
"""Check Quick binary32 and binary64 traces using Rattle's IEEE logic and native observations."""
import ctypes
import json
import os
from pathlib import Path
import random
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
pair = struct.pack("<II", 0x1E210801, 0x1E202820)
pair64 = struct.pack("<II", 0x1E613800, 0x1E611800)
if len(sys.argv) > 2:
    raise SystemExit("usage: check.py [scalar-test-quick.o]")
if len(sys.argv) == 2:
    obj = Path(sys.argv[1])
    text = section(obj.read_bytes())
    symbols = subprocess.check_output(["nm", "-n", obj], text=True)
    for name, words in [("single", pair), ("double", pair64)]:
        start, = re.findall(r"^([0-9a-f]+) [tT] app::" + name + "$", symbols, re.M)
        start = int(start, 16)
        if text[start:start + 12] != words + struct.pack("<I", 0xD65F03C0):
            raise ValueError(f"unexpected Quick {name} arithmetic or return")
    print("Matched Quick FMUL/FADD and FSUB/FDIV with RET", flush=True)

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
        ("0x1E202820", "0x1E203820", "encoding"),
        ("some (step second p.0 p.1", "some (step second p.0 y", "ordered"),
        ("eqb fpcr 0x02000000 && eqb first times", "eqb fpcr 0x03000000 && eqb first times", "reject-fz"),
        ("0x1E611800", "0x1E211800", "double-encoding"),
        ("double-step second p.0 p.1", "double-step second x p.1", "double-ordered"),
        ("0xFFF0000000000000", "0x7FF0000000000000", "negative-infinity"),
        ("0x3FD5555555555555", "0x3FD5555555555556", "round-third"),
        ("≡ 0x34000000", "≡ 0x33800001", "separate"),
        ("≡ 0x80000000", "≡ 0", "signed-zero"),
    ]:
        if model.count(old) != 1:
            raise ValueError(old)
        path.write_text(model.replace(old, new))
        run = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if run.returncode != 1 or f"in `{theorem}`" not in run.stdout:
            raise ValueError(run.stdout[:500])
        print("Rejected", new, flush=True)

    probe = root / "probe.dylib"
    subprocess.run(["clang", "-arch", "arm64", "-dynamiclib", here / "probe.s", "-o", probe], check=True)
    if any(bytes(section(probe.read_bytes())).count(w) != 1 for w in (pair, pair64)):
        raise ValueError("probe instruction mismatch")
    fn = ctypes.CDLL(str(probe)).probe
    fn.restype = ctypes.c_uint64
    fn.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint64)]
    values = [0, 0x80000000, 1, 0x80000001, 0x007FFFFF, 0x00800000, 0x3F800000,
              0x3F800001, 0xBF7FFFFF, 0xBF800000, 0x7F7FFFFF, 0x7F800000, 0xFF800000,
              0x7FC12345, 0xFF812345]
    cases = [(x, y) for x in values for y in values]
    rng = random.Random(42)
    cases += [(rng.getrandbits(32), rng.getrandbits(32)) for _ in range(31)]
    evidence = []
    for i, (x, y) in enumerate(cases):
        ctl = ctypes.c_uint64()
        result = fn(x, y, ctypes.byref(ctl))
        if ctl.value != 0x02000000:
            raise ValueError(f"unsupported FPCR {ctl.value:#x}")
        evidence.append(f"""
pub observed-{i} : run {ctl.value} times accumulate {x} {y}
    ≡ some ({result & 0xffffffff}, {result >> 32})
observed-{i} = refl
""")
    fn64 = ctypes.CDLL(str(probe)).probe64
    u64 = ctypes.c_uint64
    fn64.restype = u64
    fn64.argtypes = [u64, u64, ctypes.POINTER(u64), ctypes.POINTER(u64)]
    values64 = [
        0, 0x8000000000000000, 1, 0x8000000000000001, 0x000FFFFFFFFFFFFF,
        0x0010000000000000, 0x3FF0000000000000, 0x3FF0000000000001,
        0x4008000000000000, 0xBFF0000000000000, 0x7FEFFFFFFFFFFFFF,
        0x7FF0000000000000, 0xFFF0000000000000, 0x7FF8123456789ABC, 0xFFF0123456789ABC,
    ]
    cases64 = [(x, y) for x in values64 for y in values64]
    cases64 += [(rng.getrandbits(64), rng.getrandbits(64)) for _ in range(31)]
    for i, (x, y) in enumerate(cases64):
        ctl, divisor = u64(), u64()
        result = fn64(x, y, ctypes.byref(ctl), ctypes.byref(divisor))
        if ctl.value != 0x02000000:
            raise ValueError(f"unsupported FPCR {ctl.value:#x}")
        evidence.append(f"""
pub observed64-{i} : double-run {ctl.value} subtract divide {x} {y}
    ≡ some ({result}, {divisor.value})
observed64-{i} = refl
""")
    path.write_text(model + "".join(evidence))
    subprocess.run(cmd, check=True)
    print(f"AnTT checked both native results for {len(cases)} binary32 and {len(cases64)} binary64 pairs")
