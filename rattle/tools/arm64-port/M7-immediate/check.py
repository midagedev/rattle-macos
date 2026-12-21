# SPDX-License-Identifier: Apache-2.0
"""Check the local ARM64 arithmetic index and the M6 selector's Mach-O output."""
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


def witnesses(obj):
    text = section(obj.read_bytes())
    symbols = subprocess.check_output(["nm", "-gU", obj], text=True)
    proofs = []
    for shape in range(8):
        wide, sub, left = shape >> 2, shape >> 1 & 1, shape & 1
        for j, magnitude in enumerate((0, 7, 4095, 4096, 4097, 0xfff000, 0x1000000)):
            idx = 72 + 7 * shape + j
            label, = re.findall(rf"^([0-9a-fA-F]+) T _leaf{idx}$", symbols, re.M)
            first, second = struct.unpack_from("<II", text, int(label, 16))
            if (sub and left) or magnitude in (4097, 0x1000000):
                # No MOVK is modelled by a zero upper halfword.
                hi = second if magnitude >= 65536 else 0
                tail, ret = struct.unpack_from("<II", text, int(label, 16) + (8 if hi else 4))
                v = f"(x % {1 << (64 if wide else 32)})"
                args = f"{magnitude} {v}" if left else f"{v} {magnitude}"
                op = 0x0B000000 | wide << 31 | sub << 30 | (16 << (5 if left else 16))
                proofs.append(f"""
pub leaf-{idx} :
    (◌≡◌ {{A = ℕ}} {first} {0xd2800010 + (magnitude % 65536) * 32})
    × (◌≡◌ {{A = ℕ}} {hi} {0xf2a00010 + (magnitude >> 16) * 32 if magnitude >= 65536 else 0})
    × (◌≡◌ {{A = ℕ}} {tail} {op}) × (◌≡◌ {{A = ℕ}} {ret} {0xd65f03c0})
    × ((x : ℕ) → reg-op {tail} x (literal {first} {hi}) ≡ effect {wide} {sub} {args})
leaf-{idx} = (refl, refl, refl, refl, λ x. refl)
""")
                continue
            if second != 0xd65f03c0:
                raise ValueError(f"no RET in {idx}")
            field = str(magnitude) if magnitude < 4096 else f"(packed {magnitude})"
            # The equality checks the complete word, including both X0/W0 fields.
            proofs.append(f"""
pub leaf-{idx} : (allowed (key {wide} {sub} {left}) ≡ true)
    × (encode {wide} {sub} {field} 0 0 ≡ {first})
    × ((x : ℕ) → execute {first} x ≡ effect {wide} {sub} x {magnitude})
leaf-{idx} = (refl, refl, λ x. preserves {wide} {sub} {field} 0 0 {magnitude} x omega omega omega omega omega refl)
""")
    if len(proofs) != 56:
        raise ValueError(len(proofs))
    return "".join(proofs)


def main():
    source = (here/"src/Lib.antt").read_text()
    obj = os.environ.get("M6_O3_OBJECT")
    extra = witnesses(Path(obj)) if obj else ""
    project = json.loads((here/"antt-project.json").read_text())
    project["mounts"] = {k: str((here/v).resolve()) for k, v in project["mounts"].items()}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"src").mkdir()
        (root/"antt-project.json").write_text(json.dumps(project))

        def check(text, target=None):
            (root/"src/Lib.antt").write_text(text)
            p = subprocess.run([os.environ["ANTT"], "check", "-j", "1", "--no-cache", "src"],
                               cwd=root, capture_output=True, text=True, timeout=180)
            output = p.stdout + p.stderr
            if target is None:
                if p.returncode or "0 with holes" not in output:
                    raise ValueError(output[:1200])
                print(output, flush=True)
            elif p.returncode != 1 or f"in `{target}`" not in output:
                raise ValueError((target, output[:900]))
            else:
                print("Rejected", target, flush=True)

        check(source + extra)
        for target, before, after in [
            ("no-collision", "2 * sub + left", "sub + left"),
            ("ordered", "ltb (k % 4) 3", "ltb (k % 4) 4"),
            ("fields", "n < 31 → d < 31", "n < 33 → d < 31"),
            ("shifted-value", "m * 4096", "m * 2048"),
            ("preserves", "w / 1073741824 % 2) x", "w / 2147483648 % 2) x"),
            ("left-add", "effect wide 0 m x", "effect wide 1 m x"),
        ]:
            if before not in source:
                raise ValueError(before)
            check(source.replace(before, after, 1), target)
        if extra:
            for idx in (73, 110, 93, 127):
                prefix, body = extra.split(f"pub leaf-{idx} :", 1)
                wrong = re.sub(r"0 0 ≡ (\d+)", lambda m: f"0 0 ≡ {int(m[1]) ^ 1024}", body, count=1)
                if idx in (93, 127):
                    word = 0x4B000200 if idx == 93 else 0xF2A02010
                    wrong = body.replace(str(word), str(word ^ 32), 1)
                check(source + prefix + f"pub leaf-{idx} :" + wrong, f"leaf-{idx}")


if __name__ == "__main__":
    main()
