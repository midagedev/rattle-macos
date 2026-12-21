# SPDX-License-Identifier: Apache-2.0
"""Compare selective branch repair with independent PC remapping after boolean folds."""
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent/"M7-bool"))
import scratch


def trial(obj, exe):
    audit = scratch.audit(obj)
    code = scratch.section(obj.read_bytes())
    words = [w for w, in struct.iter_unpack("<I", code)]
    removed = {i+j for i, size in scratch.sites(words).items() for j in range(1, size)}
    if not removed:
        raise ValueError("supply an object with original three-word conditions")
    # Use a dense old-to-new map for the independent reference only.
    mapped = {}
    for i in range(len(words)):
        if i not in removed:
            mapped[i] = len(mapped)
    changes = [str(i+1) for i in sorted(removed) if i+1 not in removed]
    assert len(changes) == audit["old"]
    relocs = subprocess.check_output(["otool", "-rv", obj], text=True)
    part = relocs.split("Relocation information (__TEXT,__text)", 1)[1].split("Relocation information", 1)[0]
    relocated = {int(x, 16)//4 for x in re.findall(r"^([\da-fA-F]{8})\s+", part, re.M)}
    if relocated & removed:
        raise ValueError("relocation inside replaced sequence")
    disassembly = subprocess.check_output(["otool", "-tv", obj], text=True)
    rows = []
    expected = 0
    for addr, op in re.findall(r"^([0-9a-f]+)\s+(b(?:\.[a-z]+|l)?)\s+", disassembly, re.M):
        pc = int(addr, 16)//4
        if pc in relocated:
            continue
        word = words[pc]
        dest = scratch.direct_target(pc, word)
        if dest not in mapped or pc not in mapped:
            raise ValueError((op, pc, dest))
        expected += (mapped[dest] - mapped[pc] != dest - pc)
        rows.append(f"{pc} {word} {mapped[dest] - mapped[pc]}")
    result = subprocess.check_output([exe], input="\n".join(changes + rows), text=True)
    if not rows or not result.startswith(f"{len(changes)} folds, {len(rows)} edges, {expected} re-encoded,"):
        raise ValueError(result)
    print(result, end="")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp)/"layout"
        cmd = ["rustc", "--edition=2021", here/"relax.rs", "-o", exe]
        subprocess.run(cmd + ["--test"], check=True)
        subprocess.run([exe], check=True)
        if len(sys.argv) > 1:
            subprocess.run(cmd, check=True)
            for name in sys.argv[1:]:
                trial(Path(name), exe)


if __name__ == "__main__":
    main()
