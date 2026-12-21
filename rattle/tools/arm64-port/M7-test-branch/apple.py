# SPDX-License-Identifier: Apache-2.0
"""Check boundary encodings with Apple's assembler and read the Mach-O text."""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent/"M7-writes"))
from measure import section


def run():
    lines = [".text", ".p2align 2"]
    expected = []
    for width in (19, 14):
        limit = 1 << (width + 1)
        for delta in (-limit, -4, 0, 4, limit-4):
            field = ((delta//4) % (1 << width)) << 5
            for nz in (0, 1):
                for r in (0, 16, 30, 31):
                    suffix = str(r) if r != 31 else "zr"
                    for bit in ((0, 32) if width == 19 else (0, 1, 30, 31, 32, 33, 62, 63)):
                        reg = ("w" if bit < 32 else "x") + suffix
                        op = (0x34 if width == 19 else 0x36) + nz + 128*(bit//32)
                        args = reg if width == 19 else f"{reg}, #{bit}"
                        mnemonic = ("cb" if width == 19 else "tb") + ("nz" if nz else "z")
                        lines.append(f"{mnemonic} {args}, #{delta}")
                        expected.append((op << 24) + (bit%32 << 19) + field + r)
    with tempfile.TemporaryDirectory() as folder:
        obj = Path(folder)/"branches.o"
        subprocess.run(["clang", "-arch", "arm64", "-x", "assembler", "-c", "-", "-o", obj],
                       input="\n".join(lines)+"\n", text=True, check=True)
        actual = section(obj.read_bytes())
        if actual != struct.pack(f"<{len(expected)}I", *expected):
            raise ValueError("unexpected branch encoding")
        print(len(expected), "Apple assembler comparisons passed")


if __name__ == "__main__":
    run()
