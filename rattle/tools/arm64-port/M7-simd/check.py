# SPDX-License-Identifier: Apache-2.0
"""Validate two-address Quick EOR.16B against AnTT, clang and an ARM64 probe."""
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
quick = here.parent / "M5-quick"
base, = re.findall(r"LANE_XOR => return Some\((0x[0-9A-F]+)\)", (quick / "neon.rt").read_text())
if "self.put(base | ((src as u32) << 16) | ((dst as u32) << 5) | dst as u32);" not in (
        quick / "indexed.rt").read_text().split("fn quick_lanes(")[1].split("}")[0]:
    raise ValueError("review Quick register fields")
expected = int(base, 16) | (1 << 16)

if len(sys.argv) > 2:
    raise SystemExit("usage: check.py [vectors-quick.o]")
if len(sys.argv) == 2:
    obj = Path(sys.argv[1])
    text = section(obj.read_bytes())
    symbols = subprocess.check_output(["nm", "-n", obj], text=True)
    start, = re.findall(r"^([0-9a-f]+) [tT] app::toggle$", symbols, re.M)
    start = int(start, 16)
    # Pin the instruction position in this fixture, including its neighbours.
    dup, observed, store = struct.unpack_from("<3I", text, start + 16)
    if (dup, observed, store) != (0x4E010421, expected, 0x3D800000):
        raise ValueError(f"unexpected toggle: {dup:#x}, {observed:#x}, {store:#x}")
    print("Matched Quick toggle EOR between DUP and STR", flush=True)

model += f"""
pub emitted : 0x{expected:08X} ≡ raw 0 1
emitted = refl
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
        ("0x6E201C00 (m", "0x2E201C00 (m", "fields"),
        ("w / 65536", "w / 32768", "decoded"),
        ("regs ins.1", "regs ins.3", "execute"),
        ("(regs j)", "(regs ins.4)", "execute"),
    ]:
        if model.count(old) != 1:
            raise ValueError(old)
        path.write_text(model.replace(old, new))
        run = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if run.returncode != 1 or f"in `{theorem}`" not in run.stdout:
            raise ValueError(run.stdout[:500])
        print("Rejected", new, flush=True)

    assembly = root / "probe.s"
    probe = root / "probe"
    obj = root / "oracle.o"
    regs = [(d, m) for d in range(32) for m in range(32)]
    assembly.write_text(".text\n" + "".join(f"eor v{d}.16b, v{d}.16b, v{m}.16b\n" for d, m in regs))
    subprocess.run(["clang", "-arch", "arm64", "-c", assembly, "-o", obj], check=True)
    words = [w for w, in struct.iter_unpack("<I", section(obj.read_bytes()))]
    if words != [int(base, 16) | m << 16 | d << 5 | d for d, m in regs]:
        raise ValueError("clang disagrees with Quick EOR")
    assembly.write_text(f"""
.text
.globl _probe
_probe:
    ldr q0, [x0]
    ldr q1, [x1]
    .long {hex(expected)}
    str q0, [x0]
    str q1, [x1]
    ret
""")
    subprocess.run(["clang", "-arch", "arm64", assembly, here / "probe.c", "-o", probe], check=True)
    subprocess.run([probe], check=True, timeout=10)
    print("Checked 1024 clang encodings and 65536 native vector pairs")
