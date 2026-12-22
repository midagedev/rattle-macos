# SPDX-License-Identifier: Apache-2.0
"""Supply the complete entry, overflow target and exit for each BIC leaf."""
import re
import struct
import subprocess

from measure import section


def extract(path):
    if not path:
        # Same frame and error target as the M7-absorb reference trace.
        # These are model witnesses, not claims about a compiled artifact.
        for width, word in [(32, 0x0A210000), (64, 0x8A210000)]:
            yield width, [0x2950, 0x2C90, 0xA9BF7BFD, 0x910003FD, 0xD100C3A6, 0xEB1B00DF,
                          0x5400004A, 0x140000CB, 0x910000DF, 0xD4200000, word, 0x14000001,
                          0xAA0003E6, 0x910003BF, 0xA8C17BFD, 0xD65F03C0]
        return
    data = path.read_bytes()
    if struct.unpack_from("<I", data, 12)[0] != 1:
        raise ValueError("expected an ARM64 Mach-O object")
    text = section(data)
    # Rattle puts __TEXT,__text first in its first LC_SEGMENT_64.
    seg, size = struct.unpack_from("<II", data, 32)
    name, segment, addr, length, _, _, rel, count = struct.unpack_from("<16s16sQQ4I", data, 32 + 72)
    if (seg, name.rstrip(b"\0"), segment.rstrip(b"\0"), addr, length) != (
            0x19, b"__text", b"__TEXT", 0, len(text)) or size < 152 or rel + 8*count > len(data):
        raise ValueError("expected zero-based Rattle text with readable relocations")

    def resolved(start, n):
        if start % 4 or start + 4*n > len(text):
            raise ValueError("unaligned or missing code")
        for i in range(count):
            site, fields = struct.unpack_from("<II", data, rel + 8*i)
            length = 1 << ((fields >> 25) & 3)
            if site >= len(text) or (site < start + 4*n and site + length > start):
                raise ValueError("invalid text relocation or unresolved code in witness")
        return struct.unpack_from(f"<{n}I", text, start)

    names = subprocess.check_output(["nm", "-n", path], text=True, timeout=30)
    target, = re.findall(r"^([0-9a-fA-F]+) [Tt] _overflow$", names, re.M)
    handler = int(target, 16)
    trap, = resolved(handler, 1)
    for width, name in [(32, "app::changed32"), (64, "app::changed")]:
        offset, = re.findall(rf"^([0-9a-fA-F]+) [Tt] {name}$", names, re.M)
        start = int(offset, 16)
        words = resolved(start, 13)
        yield width, [start, handler, *words[:7], trap, *words[7:]]


def proof(width, words, label):
    args = f"u{width} " + " ".join(map(str, words))
    return f"""
pub {label} : Complete {args}
{label} = bridge {args} valid{width} xor{width} bic{width}
    (refl, refl, refl, refl, refl, refl, refl, refl, refl)
    (refl, refl, refl, refl, refl) (refl, refl, refl, refl, refl)
"""


def witnesses(path, mutants):
    proofs = []
    for width, words in extract(path):
        proofs.append(proof(width, words, f"adapter{width}"))
        for i in [1, 4, 6, 7, 9, 10, 11, 12, 13, 14, 15]:
            changed = words.copy()
            changed[i] ^= 1
            name = f"bad-adapter-{width}-{i}"
            mutants[name] = proof(width, changed, name)
    return "".join(proofs)
