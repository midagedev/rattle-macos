# SPDX-License-Identifier: Apache-2.0
"""Audit concrete post-CSET paths for an incoming X17 dependency."""
import argparse
from collections import Counter
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"M7-writes"))
from measure import section

# These operations have no implicit X17 inputs. Any explicit occurrence
# is rejected unless a raw-word test proves a full write from other inputs.
PLAIN = set("""
mov movk ldur stur cmp nop ldr sub add str msub udiv adrp ldp adds ubfx
ands subs tst ldurb ldar lsl orr sturb eor swpal lsr ldrb strb stlr adr
csel asr casal sdiv cmn ldurh ldaddal umulh mul fmov sxtw sturh sbcs
cnt.8b addv.8b rbit ldrh strh
""".split())
CODES = {0, 1, 2, 3, 6, 7, 8, 9, 10, 11, 12, 13}
REGISTER = re.compile(r"\b(?:[wx]17|ip1)\b")
LINE = re.compile(r"^\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+(\S+)\s*(.*)$")


def overwrite(w):
    if w & 31 != 17:
        return False
    # MOVN, MOVZ. MOVK is a read-modify-write.
    if w & 0xff800000 in (0x92800000, 0xd2800000):
        return True
    # ORR immediate with XZR as its first operand (MOV immediate alias).
    if w & 0xff8003e0 == 0xb20003e0:
        return True
    # LDUR or RBIT can only kill X17 when their source isn't X17.
    return (w >> 5) & 31 != 17 and (
        w & 0xffe00c00 == 0xf8400000 or w & 0xfffffc00 == 0xdac00000)


def sites(words):
    found = {}
    for i, w in enumerate(words):
        if w & 0xffff0fe0 != 0x1a9f07e0:
            continue
        rd = w & 31
        if rd == 17 and words[i+1:i+3] == [0xb3401e26, 0xd3401cc6]:
            found[i] = 3
        elif rd == 6:
            found[i] = 1
        else:
            continue
        if (((w >> 12) & 15) ^ 1) not in CODES:
            raise ValueError(f"unsupported condition at {4*i:#x}")
    if not found:
        raise ValueError("no boolean sites")
    return found


def edges(pc, w):
    if w & 0xff000010 == 0x54000000:
        return [pc+1, pc + (((w >> 5) & 0x7ffff) ^ 0x40000) - 0x40000]
    if w >> 26 == 5:
        return [pc + ((w & 0x3ffffff) ^ 0x2000000) - 0x2000000]
    return []


def direct_target(pc, w):
    # Also check incoming BL, CBZ/CBNZ and TBZ/TBNZ outside the walks.
    if w >> 26 == 37:
        return pc + ((w & 0x3ffffff) ^ 0x2000000) - 0x2000000
    if w & 0x7e000000 == 0x34000000:
        return pc + (((w >> 5) & 0x7ffff) ^ 0x40000) - 0x40000
    if w & 0x7e000000 == 0x36000000:
        return pc + (((w >> 5) & 0x3fff) ^ 0x2000) - 0x2000
    paths = edges(pc, w)
    return paths[-1] if paths else None


def audit(obj):
    words = [w for w, in struct.iter_unpack("<I", section(obj.read_bytes()))]
    found = sites(words)
    inner = {i+j for i, length in found.items() for j in range(1, length)}
    decoded = {}
    output = subprocess.check_output(["xcrun", "llvm-objdump", "-d", obj], text=True)
    for line in output.splitlines():
        match = LINE.match(line)
        if match:
            addr, w, op, operands = match.groups()
            pc = int(addr, 16)//4
            if pc >= len(words) or words[pc] != int(w, 16) or pc in decoded:
                raise ValueError(f"unexpected disassembly at {addr}")
            decoded[pc] = (op, operands.split(";", 1)[0])
    if not set(found).issubset(decoded):
        raise ValueError("missing disassembly for boolean sites")
    for pc, w in enumerate(words):
        if direct_target(pc, w) in inner:
            raise ValueError(f"branch into fold at {4*pc:#x}")
    # A later old triple is also eligible for replacement. Model it as
    # transparent to X17, even though the old sequence overwrites it.
    seen = set()
    stack = [i+n for i, n in found.items()]
    stats = Counter()
    while stack:
        pc = stack.pop()
        if pc in seen:
            continue
        seen.add(pc)
        if pc not in decoded or pc in inner:
            raise ValueError(f"unmapped or interior PC {4*pc:#x}")
        if pc in found:
            stack.append(pc+found[pc])
            continue
        w = words[pc]
        op, operands = decoded[pc]
        if w in (0xd65f03c0, 0xd4200000, 0):
            stats["return/trap"] += 1
        elif overwrite(w):
            stats["write"] += 1
        elif edges(pc, w):
            stack.extend(edges(pc, w))
        elif w >> 26 == 37:
            # ABI: IP1 is not an argument. Still follow the return path
            # as if the callee had preserved its incoming value.
            stats["call"] += 1
            stack.append(pc+1)
        elif op in PLAIN and not REGISTER.search(operands):
            stack.append(pc+1)
        else:
            raise ValueError(f"unsafe/unknown at {4*pc:#x}: {w:08x} {op} {operands}")
    stats["reachable"] = len(seen)
    stats["old"] = list(found.values()).count(3)
    stats["new"] = list(found.values()).count(1)
    return dict(stats)


def negatives(obj):
    data = bytearray(obj.read_bytes())
    text = section(data)
    words = [w for w, in struct.iter_unpack("<I", text)]
    i, length = next(iter(sites(words).items()))
    start = (i+length)*4
    if length == 3:
        for base in (0x94000000, 0x14000000, 0x54000000, 0x34000000, 0x36000000):
            scale = 1 if base >> 26 in (5, 37) else 32
            if direct_target(i-1, base + 2*scale) != i+1:
                raise ValueError("direct branch classification")
    with tempfile.TemporaryDirectory() as tmp:
        bad = Path(tmp)/"bad.o"
        # Exercise the replacement encoding on a disposable same-layout
        # object. NOPs preserve branch distances in this test only.
        if length == 3:
            projected = bytearray(data)
            code = section(projected)
            for at, width in sites(words).items():
                if width == 3:
                    struct.pack_into("<III", code, 4*at, (words[at] & ~31) | 6,
                                     0xd503201f, 0xd503201f)
            bad.write_bytes(projected)
            if audit(bad)["new"] != len(sites(words)):
                raise ValueError("missed projected CSET")
        # A read, a partial write, a load through X17, and a conditional
        # branch whose taken arm reads X17 while fallthrough returns.
        for sequence in ((0xaa1103e6,), (0xf2800011,), (0xf8400231,),
                         (0x54000040, 0xd65f03c0, 0xaa1103e6)):
            struct.pack_into(f"<{len(sequence)}I", text, start, *sequence)
            bad.write_bytes(data)
            try:
                audit(bad)
            except ValueError as err:
                if "unsafe/unknown" not in str(err):
                    raise
            else:
                raise ValueError("missed incoming scratch dependency")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("object", type=Path)
    parser.add_argument("--mutations", action="store_true")
    args = parser.parse_args()
    print(audit(args.object))
    if args.mutations:
        negatives(args.object)
        print("Rejected four X17 dependency mutations")
