# SPDX-License-Identifier: Apache-2.0
"""Bind the UBFM model to scale leaves from the native archive test."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "M6-bool"))
from check import calls, entry


def evidence(obj):
    text = calls.section(obj.read_bytes())
    symbols = subprocess.check_output(["nm", "-n", obj], text=True)
    leaves = [(f"scale_{b}_{1 << k}_{side}", k, side, 0, 1)
              for b in (32, 64) for k in (1, 4, 6) for side in (0, 1)]
    leaves.append(("half", 4, 0, 1, 2))
    src = ""
    for i, (name, k, side, n, d) in enumerate(leaves):
        _, words = entry(text, symbols, name)
        word, = [w for w in words if w >> 22 == 0xd3400000 >> 22
                 and (w >> 5) & 31 == n and w & 31 == d]
        mul = f"{1 << k} * regs {n}" if side else f"regs {n} * {1 << k}"
        theorem = "selected-left" if side else "selected"
        src += f"""
pub site-{i} : (regs : ℕ → ℕ) →
    execute 64 {word} regs ≡ ({d}, ({mul}) % 2 ^ 64)
site-{i} regs = {theorem} 0xD3400000 64 {k} {n} {d} {word} regs omega
    (word64 {k} {n} {d} omega omega omega)
"""
    return src


def check(obj):
    config = json.loads((here/"antt-project.json").read_text())
    config["mounts"] = {k: str((here/v).resolve()) for k, v in config["mounts"].items()}
    source = (here/"src/Lib.antt").read_text()
    if obj:
        source += evidence(obj)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"antt-project.json").write_text(json.dumps(config))
        (root/"src").mkdir()
        lib = root/"src/Lib.antt"
        lib.write_text(source)
        cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-cache"]
        subprocess.run(cmd + [lib.parent], check=True, timeout=120)
        tests = [
            ("word32", "0x53000000 32 k n d)", "0xD3400000 32 k n d)"),
            ("word64", "64 k n d)", "64 k d n)"),
            ("word64", "k < 64", "k < 65"),
            ("selected", "regs n * 2 ^ k", "regs n * 2 ^ (k + 1)"),
            ("selected-left", "2 ^ k * regs n", "2 ^ k * regs d"),
        ]
        if obj:
            tests.append(("site-0", "regs 0 * 2", "regs 0 * 4"))
        for name, old, new in tests:
            start = source.index("pub " + name + " :")
            changed = source[start:].replace(old, new, 1)
            if changed == source[start:]:
                raise ValueError(name)
            lib.write_text(source[:start] + changed)
            result = subprocess.run(cmd + ["--no-advice", lib], text=True, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, timeout=120)
            if result.returncode != 1 or f"in `{name}`" not in result.stdout:
                raise ValueError((name, result.stdout[:600]))
        print(f"Rejected {len(tests)} mutations")


if __name__ == "__main__":
    if len(sys.argv) > 2:
        raise SystemExit("usage: proof.py [native.o]")
    check(Path(sys.argv[1]) if len(sys.argv) == 2 else None)
