# SPDX-License-Identifier: Apache-2.0
"""Compare local control-flow edges across two actual O3 assembler builds."""
from pathlib import Path
import re
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "M7-bool"))
import scratch


def graph(path):
    scratch.audit(path)
    words = [w for w, in struct.iter_unpack("<I", scratch.section(path.read_bytes()))]
    sites = scratch.sites(words)
    interior = {pc+j for pc, width in sites.items() for j in range(1, width)}
    relocs = subprocess.check_output(["otool", "-rv", path], text=True)
    part = relocs.split("Relocation information (__TEXT,__text)", 1)[1].split("Relocation information", 1)[0]
    relocated = {int(x, 16)//4 for x in re.findall(r"^([\da-fA-F]{8})\s+", part, re.M)}
    dis = subprocess.check_output(["otool", "-tv", path], text=True)
    branches = []
    for addr, op in re.findall(r"^([0-9a-f]+)\s+(b(?:\.[a-z]+|l)?|[ct]bn?z)\s+", dis, re.M):
        pc = int(addr, 16)//4
        if pc in relocated:
            continue
        w = words[pc]
        dest = scratch.direct_target(pc, w)
        branches.append((pc, op, dest, w))
    # Zero can be an intentional UDF trap. Keep every targeted zero.
    targets = {dest for _, _, dest, _ in branches}
    rank = {}
    for pc, w in enumerate(words):
        if (w or pc in targets) and pc not in interior:
            rank[pc] = len(rank)
    edges = {}
    for pc, op, dest, w in branches:
        if pc not in rank or dest not in rank:
            raise ValueError((pc, op, dest))
        mask = 0xfc000000 if op in ("b", "bl") else 0xfff8001f if op.startswith("t") else 0xff00001f
        edges[rank[pc]] = (op, w & mask, rank[dest])
    return len(rank), {rank[p]: words[p] >> 5 for p in sites}, edges


def compare(old, new):
    if not old[1] or not old[2]:
        raise ValueError("empty comparison")
    for label, a, b in zip(("length", "conditions", "edges"), old, new):
        if a != b:
            if isinstance(a, dict):
                key = next(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
                raise ValueError((label, key, a.get(key), b.get(key)))
            raise ValueError((label, a, b))


if __name__ == "__main__":
    a, b = map(graph, map(Path, sys.argv[1:3]))
    compare(a, b)
    print(f"Matched {len(a[1])} conditions and {len(a[2])} local edges")
    if sys.argv[3:] != ["--mutations"]:
        sys.exit(0)
    # Corrupt actual object bytes, preserving the branch class.
    import tempfile
    path = Path(sys.argv[2])
    data = path.read_bytes()
    code = scratch.section(data)
    offset = data.index(code)
    words = [w for w, in struct.iter_unpack("<I", code)]
    site = next(iter(scratch.sites(words)))
    branch = next(i for i, w in enumerate(words) if w >> 26 == 5
                  and scratch.direct_target(i, w) == i+4 and words[i+4] == 0)
    with tempfile.TemporaryDirectory() as tmp:
        mutant = Path(tmp)/"mutant.o"
        for pc, flip, label in [(branch, 1, "trap target"), (site, 4096, "condition")]:
            changed = bytearray(data)
            struct.pack_into("<I", changed, offset+4*pc, words[pc] ^ flip)
            mutant.write_bytes(changed)
            try:
                compare(a, graph(mutant))
            except ValueError as error:
                print(f"Rejected altered {label}: {error}")
            else:
                raise AssertionError(label)
