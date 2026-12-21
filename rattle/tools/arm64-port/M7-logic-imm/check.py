# SPDX-License-Identifier: Apache-2.0
"""Check the 96 logical leaves in the M6-o3 Mach-O fixture."""
import argparse
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"M7-writes"))
from measure import section

MASKS = (0, 255, 4096, 0x55555555, 0x80000001, 0x1234, 0xffffffff, 0x8000000000000001)
DIRECT = ({1, 2, 3, 4}, {1, 2, 6, 7})
RET = 0xd65f03c0


def examples(obj):
    text = section(obj.read_bytes())
    symbols = subprocess.check_output(["nm", "-gU", obj], text=True)
    for idx in range(176, 272):
        offset, = re.findall(rf"^([0-9a-fA-F]+) T _leaf{idx}$", symbols, re.M)
        wide, rem = divmod(idx-176, 48)
        op, rem = divmod(rem, 16)
        left, j = divmod(rem, 8)
        m = MASKS[j]
        count = 2 if j in DIRECT[wide] else 3 + sum(bool(m >> k & 65535) for k in (16, 32, 48))
        words = struct.unpack_from(f"<{count}I", text, int(offset, 16))
        yield f"leaf-{idx}", wide, op, ("false", "true")[left], m, words


def witness(label, wide, op, left, m, words):
    if len(words) == 2:
        word, ret = words
        return f"""
pub {label} : (◌≡◌ {{A = ℕ}} {ret} {RET})
    × ((regs : ℕ → ℕ) (i : ℕ) → run {word} regs i ≡
        cond (eqb i 0) (mid {wide} {op} {left} (regs 0) {m}) (regs i))
{label} = (refl, direct {wide} {op} 0 0 {m} {word} {left}
    (omega, omega, omega, omega, refl, refl, refl, refl, refl, refl, refl))
"""
    first, *keeps, last, ret = words
    seq = "(" + " ∷ ".join([*map(str, keeps), "[]"]) + ")"
    valid = "refl"
    for _ in keeps:
        valid = f"(refl, refl, {valid})"
    return f"""
pub {label} : (◌≡◌ {{A = ℕ}} {ret} {RET})
    × ((x : ℕ) → reg-run {first} {seq} {last} x ≡ mid {wide} {op} {left} x {m})
{label} = (refl, fallback {wide} {op} {left} {m} {first} {seq} {last}
    (omega, omega, refl, refl, {valid}, refl, refl))
"""


def main(obj):
    source = (HERE/"src/Lib.antt").read_text()
    # Boundary cases also exercise the proof without an archive.
    tests = [
        ("simple", 0, 0, "false", 255, (0x12001c00, RET)),
        ("repeated", 0, 0, "true", 0x55555555, (0x1200f000, RET)),
        ("wrap", 1, 2, "true", 0x8000000000000001, (0xd2410400, RET)),
        ("via-register", 1, 0, "false", 0x55555555, (0xd28aaab0, 0xf2aaaab0, 0x8a100000, RET)),
    ]
    if obj:
        tests.extend(examples(obj))
    project = json.loads((HERE/"antt-project.json").read_text())
    project["mounts"] = {k: str((HERE/v).resolve()) for k,v in project["mounts"].items()}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"antt-project.json").write_text(json.dumps(project))
        (root/"src").mkdir()
        path = root/"src/Lib.antt"
        cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-cache", "--no-advice", path]
        path.write_text(source + "".join(witness(*row) for row in tests))
        subprocess.run(cmd, check=True, timeout=900)
        bad = {}
        for i, (label, wide, op, left, m, words) in enumerate(tests):
            changed = list(words)
            if len(changed) == 2:
                changed[0] ^= (1, 32, 1024, 1 << 29, 1 << 31)[i % 5]
            else:
                changed[i % len(changed)] ^= 1
            bad[label] = witness(label, wide, op, left, m, changed)
        for name, word in [("w-n", 0x12401c00), ("ones", 0x12007c00), ("size-one", 0x1200f800)]:
            bad[name] = f"\npub {name} : legal {word} ≡ true\n{name} = refl\n"
        path.write_text(source + "".join(bad.values()))
        p = subprocess.run(cmd, text=True, capture_output=True, timeout=900)
        log = p.stdout + p.stderr
        missing = [label for label in bad if f"in `{label}`" not in log]
        if p.returncode != 1 or missing:
            raise ValueError((missing, log[:850]))
        print(f"Verified {len(tests)-4} artifact leaves and four probes, rejected {len(bad)} mutations")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--object", type=Path, default=os.environ.get("M6_O3_OBJECT"))
    main(parser.parse_args().object)
