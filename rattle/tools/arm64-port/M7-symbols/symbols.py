# SPDX-License-Identifier: Apache-2.0
"""Produce candidates only. Symbols.antt checks all facts from Validate.Image."""
from collections import Counter
import re
import struct


def symbols(binary: bytes) -> dict[str, tuple[int, int]]:
    """Propose (PC, nlist index) for each unique UTF-8 text symbol."""
    def word(pos):
        return struct.unpack_from("<I", binary, pos)[0]

    pos = 32
    end = pos + word(20)
    if end > len(binary) or word(16) != 14:
        raise ValueError("not the native linker command layout")
    tables = []
    for _ in range(word(16)):
        cmd, size = word(pos), word(pos+4)
        if size < 8 or size % 8 or pos+size > end:
            raise ValueError("bad load command")
        if cmd == 2:
            if size != 24:
                raise ValueError("bad LC_SYMTAB")
            tables.append(struct.unpack_from("<IIII", binary, pos+8))
        pos += size
    if pos != end or len(tables) != 1:
        raise ValueError("expected exactly one LC_SYMTAB")
    start, n, strings, length = tables[0]
    if not end <= start <= start + 16*n <= strings <= strings + length <= len(binary):
        raise ValueError("symbol tables out of bounds")
    seen, result = Counter(), {}
    for i in range(n):
        key, typ, sect, _, pc = struct.unpack_from("<IBBHQ", binary, start + 16*i)
        if key == 0:
            continue
        if key >= length:
            raise ValueError("n_strx out of bounds")
        p = strings + key
        name = binary[p:binary.index(b"\0", p, strings + length)].decode("utf8")
        seen[name] += 1
        if typ in (14, 15) and sect == 1 and pc % 4 == 0:
            result[name] = pc, i
    return {k: v for k, v in result.items() if seen[k] == 1}


def certificate(label: str, name: str, pc: int, row: int) -> str:
    """Return an AnTT claim and proof. Import Named, certify, refl and lists."""
    if not re.fullmatch("[a-zA-Z][a-zA-Z0-9-]*", label):
        raise ValueError("bad declaration label")
    if type(pc) is not int or type(row) is not int or not 0 <= pc < 2**64 or not 0 <= row < 2**32:
        raise ValueError("bad PC or nlist index")
    encoded = "[ " + ", ".join(map(str, name.encode("utf8"))) + " ]"
    return (f"\npub {label} : Named {encoded} {pc}\n"
            f"{label} = certify {encoded} {pc} {row} refl\n")
