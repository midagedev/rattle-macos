# SPDX-License-Identifier: Apache-2.0
"""Check explicitly narrowed baseline integer results against Python."""
from itertools import product
from pathlib import Path
import subprocess
import tempfile

here = Path(__file__).resolve().parent
mask = (1 << 32) - 1
inputs = [(1 << 64) - 1, 1 << 32, 1 << 31, 1, 31, 32, 0]


def reference(op, x, y):
    a, b = x & mask, y & mask
    signed = a if a < 1 << 31 else a - (1 << 32)
    count = b % 32
    return [a & b, a | b, a ^ b, a + b, a - b, a * b, a,
            a << count, a >> count, signed >> count][op] & mask


with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp)/"narrow"
    subprocess.run(["bash", here.parents[1]/"rattle-mac/build.sh",
                    here/"crates", "-o", exe], check=True)
    lines = subprocess.check_output([exe], text=True, timeout=30).splitlines()
    for args, line in zip(product(range(10), inputs, inputs), lines, strict=True):
        expected = (*args, reference(*args))
        if tuple(map(int, line.split())) != expected:
            raise ValueError(f"expected {expected}, got {line}")
    print(f"Matched {len(lines)} baseline narrowing cases")
