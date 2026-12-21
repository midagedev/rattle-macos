# SPDX-License-Identifier: Apache-2.0
"""Independent checks for existing Mach-O packing fixtures. Never executes the input."""
import argparse
from pathlib import Path
import re
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent/"M7-writes"))
from measure import section

NAMES = ("pack_le32", "pack_be32", "pack_le64", "pack_be64", "unpack_le32", "unpack_be32")
EXIT = (0x910003BF, 0xA8C17BFD, 0xD65F03C0)
UNKNOWN = 1 << 64


def require(test, reason):
    if not test:
        raise ValueError(reason)


def reject(reason, test, *args):
    try:
        test(*args)
    except ValueError as error:
        if str(error) == reason:
            return
        raise
    raise ValueError(f"accepted mutation: {reason}")


def read(path, names=NAMES):
    code = bytes(section(path.read_bytes()))
    symbols = subprocess.check_output(["nm", "-n", path], text=True)
    headers = subprocess.check_output(["otool", "-l", path], text=True)
    base, = re.findall(r"sectname __text\s+segname __TEXT\s+addr (0x[0-9a-fA-F]+)", headers)
    require(int(base, 16) == 0, "expected zero-based text object")
    relocs = {}
    active = False
    for line in subprocess.check_output(["otool", "-rv", path], text=True).splitlines():
        if line.startswith("Relocation information"):
            active = "(__TEXT,__text)" in line
        if active and re.match(r"^[0-9a-fA-F]{8}\s", line):
            addr, *fields = line.split()
            relocs.setdefault(int(addr, 16), []).append(fields)
    trap = re.findall(r"^([a-fA-F0-9]+) [Tt] _overflow$", symbols, re.M)
    if trap:
        offset, = (int(x, 16) for x in trap)
        require(struct.unpack_from("<I", code, offset)[0] == 0xD4200000, "overflow trap")
        require(offset not in relocs, "relocated trap")
    else:
        offset = None
    result = {}
    for name in names:
        entries = re.findall(r"^([a-fA-F0-9]+) [Tt] app::" + name + "$", symbols, re.M)
        site, = [int(x, 16) for x in entries if code.startswith(bytes.fromhex("fd7bbfa9"), int(x, 16))]
        words = []
        for pos in range(site, min(site+1024, len(code)), 4):
            words.append(struct.unpack_from("<I", code, pos)[0])
            if words[-1] == EXIT[-1]:
                break
        require(tuple(words[-3:]) == EXIT, "frame exit")
        require(not any(site <= p < site + 4*len(words) and p != site + 20 for p in relocs),
                "unexpected body relocation")
        result[name] = (site, tuple(words), offset, relocs.get(site+20, []))
    return result


def guard(site, words, trap, relocs):
    require(words[:2] == (0xA9BF7BFD, 0x910003FD) and words[2] & 0xFFC003FF == 0xD10003A6
            and words[3:5] == (0xEB1B00DF, 0x5400004A) and words[6] == 0x910000DF, "guard shape")
    size = words[2] >> 10 & 4095
    require(size % 16 == 0, "unaligned frame")
    require(words[5] >> 26 == 5, "not B")
    delta = (words[5] & 0x3ffffff) - ((words[5] >> 25 & 1) << 26)
    if relocs:
        require(relocs == [["True", "long", "True", "BR26", "False", "_overflow"]]
                and delta == 0, "overflow relocation")
    else:
        require(trap is not None and site+20+4*delta == trap, "overflow target")
    return size


def guarded(entry):
    site, words, trap, relocs = entry
    size = guard(*entry)
    reject("unaligned frame", guard, site, words[:2]+(words[2]^1024,)+words[3:], trap, relocs)
    reject("overflow relocation" if relocs else "overflow target", guard,
           site, words[:5]+(words[5]^1,)+words[6:], trap, relocs)
    reject("overflow relocation", guard, site, words, trap,
           [["True", "long", "True", "BR26", "False", "_other"]])
    return size


def optimized(name, body):
    # The packing selector has exactly four shapes. Do not permit other
    # data-processing operations merely because the adapter accepts them.
    op = {"le32": (0x2A0003E0,), "be32": (0x5AC00800,), "le64": (), "be64": (0xDAC00C00,)}
    require(body == op[name[-4:]] + (0x14000001, 0xAA0003E6), "packing replacement")


def provenance(body, frame):
    # One bit-set per output bit. Distinguish every input bit, not just
    # each byte. A 65th bit marks a dependency on untracked state.
    regs = {0: [1 << i for i in range(64)], 6: [UNKNOWN]*64, 17: [UNKNOWN]*64}
    stack = [UNKNOWN]*(frame*8)
    shift = None
    for w in body:
        if w == 0xAA0003E6:
            regs[6] = regs[0][:]
        elif w in (0xD3407CC6, 0xD3401CC6):
            stop = (w >> 10 & 63) + 1
            regs[6][stop:] = [0]*(64-stop)
        elif w & 0xFFE0001F == 0xD2800003:
            shift = w >> 5 & 65535
        elif w in (0x9AC324C6, 0x9AC320C6):
            require(shift is not None and shift < 64 and not shift % 8, "shift count")
            delta = shift if w == 0x9AC324C6 else -shift
            regs[6] = [regs[6][i+delta] if 0 <= i+delta < 64 else 0 for i in range(64)]
        elif w == 0xAA1100C6:
            regs[6] = [x | y for x, y in zip(regs[6], regs[17])]
        elif w == 0xEA0600DF:
            continue
        elif w & 0xFFC003FF == 0xD10003A6:
            regs[6] = [UNKNOWN]*64
        else:
            op = w & 0xFFE00FFF
            require(op in (0x380003A6, 0x384003A6, 0xF80003A6, 0xF84003A6, 0xF84003B1),
                    "unknown operation")
            bits = 8 << (w >> 30)
            disp = (w >> 12 & 511) - ((w >> 20 & 1) << 9)
            at = (frame + disp)*8
            require(0 <= at and at + bits <= len(stack), "stack bounds")
            if w & (1 << 22):
                regs[w & 31] = stack[at:at+bits] + [0]*(64-bits)
            else:
                stack[at:at+bits] = regs[w & 31][:bits]
    return regs[6]


def candidate(name, body, frame):
    width = int(name[-2:])
    result = provenance(body, frame)
    mask = width - 8 if "_be" in name else 0
    require(result[:width] == [1 << (i ^ mask) for i in range(width)], "wrong input bit")
    if name.startswith("unpack"):
        require(not any(result[width:]), "noncanonical integer")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, help="pre-replacement O3 packing object (not plain baseline)")
    parser.add_argument("--native", type=Path, help="optimized packing.o")
    args = parser.parse_args()
    if not (args.native or args.candidate):
        parser.error("provide at least one existing object")
    old = read(args.candidate, NAMES + ("duplicate",)) if args.candidate else {}
    new = read(args.native) if args.native else {}
    for name, entry in old.items():
        frame = guarded(entry)
        body = entry[1][7:-3]
        if name == "duplicate":
            reject("wrong input bit", candidate, "pack_le32", body, frame)
            reject("wrong input bit", candidate, "pack_be32", body, frame)
            require(provenance(body, frame)[:32] == [1 << (i if i < 16 or i >= 24 else i-8)
                                                     for i in range(32)], "wrong duplicate")
            print("duplicate fallback distinguished from identity and reversal")
            continue
        candidate(name, body, frame)
        reject("wrong input bit", candidate, name, body+(0xD3401CC6,), frame)
        reject("stack bounds", candidate, name, body+(0xF80003A6,), frame)
        reject("shift count", candidate, name, body+(0xD2800023, 0x9AC320C6), frame)
        reject("wrong input bit", candidate, name, body+(0xF85F83B1, 0xAA1100C6), frame)
        if name.startswith("unpack"):
            reject("noncanonical integer", candidate, "unpack_le32", (0xAA0003E6,), frame)
        print(name, "candidate bit dependencies and overflow guard checked")
    if old and new:
        duplicate = read(args.native, ("duplicate",))["duplicate"]
        guarded(duplicate)
        require(duplicate[1][:5] + duplicate[1][6:] == old["duplicate"][1][:5] + old["duplicate"][1][6:],
                "duplicate fallback changed")
    for name, entry in new.items():
        guarded(entry)
        body = entry[1][7:-3]
        optimized(name, body)
        for extra in (0x10000000, 0x90000000, 0x910003FF, 0xAA0003FD, 0xAA0003FE):
            reject("packing replacement", optimized, name, (extra,)+body)
        if old:
            require(entry[1][:5] == old[name][1][:5], "frame changed")
        print(name, "replacement and overflow guard checked")


if __name__ == "__main__":
    main()
