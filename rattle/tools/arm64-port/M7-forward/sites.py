# SPDX-License-Identifier: Apache-2.0
"""Read-only certificates for a matched assembler object pair and executable."""
import bisect
from collections import Counter
import re
import struct
import subprocess

from frame import walk


def text(path, kind):
    data = path.read_bytes()
    magic, cpu, _, filetype, count = struct.unpack_from("<5I", data)
    if (magic, cpu, filetype) != (0xfeedfacf, 0x100000c, kind):
        raise ValueError(path)
    sections = []
    pos = 32
    for _ in range(count):
        cmd, size = struct.unpack_from("<II", data, pos)
        if cmd == 25:
            for i in range(struct.unpack_from("<I", data, pos+64)[0]):
                name, seg, addr, n, off, _, reloc, num = struct.unpack_from(
                    "<16s16sQQIIII", data, pos+72+80*i)
                if (seg.rstrip(b"\0"), name.rstrip(b"\0")) == (b"__TEXT", b"__text"):
                    sections.append((addr, n, off, reloc, num))
        pos += size
    (base, length, offset, reloc, num), = sections
    if length % 4 or base % 4:
        raise ValueError(path)
    code = struct.unpack_from(f"<{length//4}I", data, offset)
    blocked = set()
    for i in range(num):
        pc, flags = struct.unpack_from("<II", data, reloc+8*i)
        end = pc + (1 << (flags >> 25 & 3))
        if end > length:
            raise ValueError("unexpected text relocation")
        blocked.update(range(pc//4, (end+3)//4))
    symbols = {}
    for line in subprocess.check_output(["nm", "-n", path], text=True).splitlines():
        match = re.match(r"^([0-9a-f]+) [tT] (.+)$", line)
        if match:
            pc = int(match[1], 16) - base
            if 0 <= pc < length:
                symbols.setdefault(pc//4, set()).add(match[2])
    return base, code, blocked, symbols


def branches(code):
    for i, w in enumerate(code):
        if w & 0x7c000000 == 0x14000000:
            field, width = w, 26
        elif w >> 24 == 0x54 or w & 0x7e000000 == 0x34000000:
            field, width = w >> 5, 19
        elif w & 0x7e000000 == 0x36000000:
            field, width = w >> 5, 14
        else:
            continue
        sign = 1 << (width-1)
        yield i, i + (field & (sign-1)) - (field & sign)


def indexed_changes(old, new, starts):
    """Recognize only the separate M7-indexed transformation."""
    for a, end in zip(starts, starts[1:]):
        if end-a < 11:
            continue
        frame = old[a+2] >> 10 & 4095
        for i in range(a+7, end-3):
            m = old[i]
            if m & 0xffe0001f != 0x92800011:
                continue
            distance = (m >> 5 & 65535)+1
            dst = old[i+3] & 31
            if not 256 < distance <= frame or distance % 8 or dst not in (0, 1, 6):
                continue
            expected = 0xd503201f if dst == 6 else 0xaa0603e0 | dst
            if (old[i:i+4] == (m, 0xf8316ba6, m, 0xf8716ba0 | dst)
                    and new[i:i+4] == (m, 0xf8316ba6, 0xd503201f, expected)):
                yield a, i


def sites(directory):
    _, old, rel, names = text(directory / "old.o", 1)
    _, new, new_rel, new_names = text(directory / "native.o", 1)
    base, exe, live_rel, symbols = text(directory / "native", 2)
    if len(old) != len(new) or rel != new_rel or names != new_names or len(exe) < len(new):
        raise ValueError("expected matching object layout")
    starts = sorted(names) + [len(old)]
    edges = list(branches(exe))
    blocked = rel | live_rel | set(symbols) | set(names)
    blocked.update(dest for _, dest in edges)
    blocked.update(dest for _, dest in branches(old))
    overflow, = [i for i, labels in symbols.items() if "_overflow" in labels]
    active = set()
    expected = Counter((name, int(n)) for n, name in re.findall(
        r"^native-local forward (\d+) (.+)$", (directory / "native.log").read_text(), re.M))
    # M6-native also packs an argument pair in some prologues. Only
    # exclude the exact four-word rewrite, with its own logged name.
    paired = Counter(re.findall(r"^native-local pair (.+)$",
                               (directory / "native.log").read_text(), re.M))
    skip = set()
    for a in names:
        if (old[a+7:a+11] == (0xaa0003e6, 0xf81e83a6, 0xaa0103e6, 0xf81e03a6)
                and new[a+7:a+11] == (0xa93e03a1, 0xaa0103e6, 0xd503201f, 0xd503201f)
                and exe[a+7:a+11] == new[a+7:a+11]):
            name, = [n for n in names[a] if paired[n]]
            paired[name] -= 1
            skip.update(range(a+7, a+11))
    if +paired:
        raise ValueError(f"missing packed prologues: {+paired}")
    indexed = Counter((name, int(n)) for n, name in re.findall(
        r"^native-local indexed (\d+) (.+)$", (directory / "native.log").read_text(), re.M))
    excluded = Counter()
    for entry, i in indexed_changes(old, new, starts):
        if exe[i:i+4] != new[i:i+4]:
            raise ValueError("linked indexed rewrite mismatch")
        excluded[entry] += 1
        skip.update((i+2, i+3))
    for a, n in excluded.items():
        key, = [k for k in indexed if k[0] in names[a] and k[1] == n and indexed[k]]
        indexed[key] -= 1
    if +indexed:
        raise ValueError(f"missing indexed rewrites: {+indexed}")
    counts = Counter()
    proofs = {}
    for i, (l, w) in enumerate(zip(old, new)):
        if l == w or i in skip:
            continue
        index = bisect.bisect_right(starts, i)-1
        a, end = starts[index:index+2]
        if i-1 in skip or i < a+8 or i in blocked or i-1 in blocked:
            raise ValueError(f"possible alternate entry or relocation at {4*i:#x}")
        if not counts[a]:
            pro = old[a:a+7]
            if (pro[:2] != (0xa9bf7bfd, 0x910003fd) or pro[2] & 0xffc003ff != 0xd10003a6
                    or pro[3:5] != (0xeb1b00df, 0x5400004a) or pro[5] >> 26 != 5
                    or pro[6] != 0x910000df or exe[a:a+5] != pro[:5]
                    or exe[a+5] >> 26 != 5 or exe[a+6] != pro[6]
                    or not names[a].intersection(symbols.get(a, ()))
                    or any(x & 0xfe000000 == 0xd6000000 and x != 0xd65f03c0
                           for x in exe[a:end])):
                raise ValueError(f"unexpected frame or indirect control transfer at {4*a:#x}")
            if any(exe[j] != new[j] and j not in rel for j in range(a, end)):
                raise ValueError(f"unexplained linked change in function at {4*a:#x}")
            active.update(walk(exe, a, end, overflow))
        if i-1 not in active or i not in active:
            raise ValueError(f"site outside active frame at {4*i:#x}")
        frame = old[a+2] >> 10 & 4095
        s = old[i-1]
        if not frame or frame % 16 or new[i-1] != s or exe[i-1:i+1] != (s, w):
            raise ValueError(f"invalid frame or changed linked pair at {4*i:#x}")
        counts[a] += 1
        proofs.setdefault((s, l, frame, w), base+4*i)
    for src, dest in edges:
        if not 0 <= dest < len(old):
            continue
        index = bisect.bisect_right(starts, dest)-1
        a, end = starts[index:index+2]
        if a in counts and dest != a and not a <= src < end:
            raise ValueError(f"external branch into body at {4*dest:#x}")
    print(f"{len(active)} linked instruction positions reached in active frames")
    if not counts:
        raise ValueError("no forwarded instructions")
    for a, n in counts.items():
        key, = [k for k in expected if k[0] in names[a] and k[1] == n and expected[k]]
        expected[key] -= 1
    if +expected:
        raise ValueError(f"missing sites: {+expected}")
    indexed_count = sum(excluded.values())
    print(f"Separated {(len(skip)-2*indexed_count)//4} packed prologues and {indexed_count} indexed sites")
    print(f"{sum(counts.values())} sites in {len(counts)} functions, {len(proofs)} distinct tuples")
    for words, pc in proofs.items():
        args = " ".join(map(str, words))
        yield (f"pub site-{pc:x} : FromEntry {args}\n"
               f"site-{pc:x} = from_entry {args} (certify {args} refl refl refl omega omega omega refl)\n")
