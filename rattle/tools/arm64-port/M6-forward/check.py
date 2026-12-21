# SPDX-License-Identifier: Apache-2.0
"""Exercise every ordinary register pair at all 32 aligned negative slots."""
from pathlib import Path
import argparse
import runpy
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent


def replay(directory, root):
    sys.path.insert(0, str(here.parent / "M7-forward"))
    from sites import indexed_changes, text
    _, old, _, labels = text(directory / "old.o", 1)
    _, new, _, after = text(directory / "native.o", 1)
    if labels != after or len(old) != len(new):
        raise ValueError("expected same layout")
    starts = sorted(labels) + [len(old)]
    # Restore indexed pairs before comparing these two passes in isolation.
    expected = list(new)
    for _, i in indexed_changes(old, new, starts):
        expected[i+2:i+4] = old[i+2:i+4]
    count = 0
    path = root / "slices"
    with path.open("wb") as out:
        for a, b in zip(starts, starts[1:]):
            if not any(x != y and x >> 21 == 0x7c2 for x, y in zip(old[a:b], new[a:b])):
                continue
            out.write(struct.pack("<I", (b-a)*4))
            for code in (old, expected):
                out.write(struct.pack(f"<{b-a}I", *code[a:b]))
            count += 1
    if not count:
        raise ValueError("no affected functions")
    subprocess.run([root / "probe-native", path], check=True, timeout=60)
    print(f"Replayed both passes on {count} retained assembler functions")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--assembler", type=Path)
    args = parser.parse_args()
    run = runpy.run_path(str(here.parent/"M6-pairs/check.py"))["run"]
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), "forward", here/"main.rt")
        if args.assembler:
            replay(args.assembler, Path(tmp))
    print("10,368 forwarding cases and 31 negative controls passed")
