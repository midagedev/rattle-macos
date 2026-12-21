# SPDX-License-Identifier: Apache-2.0
"""Check ADD/SUB with LSL against M6 arithmetic and optional Mach-O words."""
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


def extract(obj):
    text = section(obj.read_bytes())
    symbols = subprocess.check_output(["nm", "-n", obj], text=True)
    entries = [(int(addr, 16), name) for addr, name in re.findall(
        r"^([0-9a-fA-F]+) [tT] (.+)$", symbols, re.M)]
    proofs = ""
    for name, sf, op, k in [
        ("add64", 1, 0, 4), ("sub64", 1, 1, 5), ("add32", 0, 0, 8),
        ("sub32", 1, 1, 3), ("wrap32", 0, 1, 6),
    ]:
        start, = [a for a, label in entries if label == "app::" + name]
        end = min((a for a, _ in entries if a > start), default=len(text))
        word, = [w for w, in struct.iter_unpack("<I", text[start:end])
                 if w & 0x3fe00000 == 0x0b000000]
        width = 64 if sf else 32
        factor = 1 + ((1 << width) - (1 << k) if op else 1 << k)
        theorem = ("sub" if op else "add") + str(width)
        proofs += f"""
pub emitted-{name} : 0x{word:08X} ≡ raw {sf} {op} {k} 0 0
emitted-{name} = refl

pub run-{name} : (regs : ℕ → ℕ) →
    step (decode 0x{word:08X}) regs ≡ (0, (regs 0 * {factor}) % (2 ^ {width}))
run-{name} regs = ap (λ w. step (decode w) regs) emitted-{name}
    ∙ {theorem} regs {k} 0 0 omega omega omega
"""
    return proofs


if len(sys.argv) > 2:
    raise SystemExit("usage: check.py [optimized-product-test.o]")
if len(sys.argv) == 2:
    model = "from std.Path use refl\n" + model + extract(Path(sys.argv[1]))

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
        ("0x0B000000)", "0x0B400000)", "fields"),
        ("w / 1024 % 64", "w / 1024 % 32", "decoded"),
        ("regs ins.3", "regs ins.6", "add32"),
        ("x + m - shifted", "x - shifted", "sub32"),
        ("4294967289", "4294967290", "narrow"),
    ]:
        if old not in model:
            raise ValueError(old)
        path.write_text(model.replace(old, new, 1))
        run = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if run.returncode != 1 or f"in `{theorem}`" not in run.stdout:
            raise ValueError(run.stdout[:500])
        print("Rejected", new)
