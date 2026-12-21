# SPDX-License-Identifier: Apache-2.0
"""Check the actual __text relocation table before linking a negative ADDEND."""
import struct
import subprocess


def sites(data):
    magic, cpu, _, kind, ncmds, size = struct.unpack_from("<6I", data)
    if (magic, cpu, kind) != (0xfeedfacf, 0x100000c, 1) or 32 + size > len(data):
        raise ValueError("expected a thin arm64 object")
    tables = []
    pos = 32
    for _ in range(ncmds):
        cmd, width = struct.unpack_from("<II", data, pos)
        if width < 8 or pos + width > 32 + size:
            raise ValueError("bad load command")
        if cmd == 0x19:
            count, = struct.unpack_from("<I", data, pos + 64)
            if width != 72 + 80 * count:
                raise ValueError("bad segment")
            for i in range(count):
                name, owner, offset, n = struct.unpack_from("<16s16s24xII", data, pos + 72 + 80*i)
                if (name.rstrip(b"\0"), owner.rstrip(b"\0")) == (b"__text", b"__TEXT"):
                    tables.append((offset, n))
        pos += width
    (start, count), = tables
    if count != 4 or start < pos or start + 32 > len(data):
        raise ValueError("expected two paired text relocations")
    return {4: start, 0: start + 16}


def check(data, offsets, field):
    malformed = []
    for site, pos in offsets.items():
        addr, add, paired, page = struct.unpack_from("<IIII", data, pos)
        if (addr, paired) != (site, site) or (page >> 24) != (0x4c if site else 0x3d):
            raise ValueError("invalid PAGE21/PAGEOFF12 pair")
        if add & 0xffffff != field or (add >> 24) not in (0xa4, 0xff):
            raise ValueError("unexpected ADDEND field or flags")
        if add >> 24 == 0xff:
            malformed.append(pos + 7)
    return malformed


def checked_object(original, field):
    folder = original.parent
    raw = original.read_bytes()
    offsets = sites(raw)
    malformed = check(raw, offsets, field)
    if malformed and len(malformed) != 2:
        raise ValueError("inconsistent assembler flags")
    if not malformed:
        print("Original Apple assembler ADDEND flags valid, using unmodified object", flush=True)
        obj = original
    else:
        # Keep the original intact and require an actual linker refusal.
        failed = subprocess.run(["clang", "-arch", "arm64", original, "data.s", "-o", "invalid"],
                                cwd=folder, capture_output=True, text=True)
        if not failed.returncode or "relocation" not in failed.stderr.lower():
            raise ValueError("expected invalid relocation diagnostic: " + failed.stderr)
        print("Original malformed ADDENDs rejected:", failed.stderr.splitlines()[0], flush=True)
        copy = bytearray(raw)
        for index in malformed:
            copy[index] = 0xa4
        obj = folder / "corrected.o"
        obj.write_bytes(copy)
        print("Linking distinct corrected.o with ADDEND flag bytes 0xff -> 0xa4 at",
              malformed, flush=True)
    good = obj.read_bytes()
    if check(good, offsets, field) or raw != original.read_bytes():
        raise ValueError("bad negative fixture or changed original")
    for byte, reason in [(4, "wrong payload"), (7, "wrong flags"), (8, "wrong pair site")]:
        broken = bytearray(good)
        broken[offsets[0] + byte] ^= 1
        try:
            check(broken, offsets, field)
        except ValueError:
            continue
        raise ValueError("missed " + reason)
    print("Rejected three malformed relocation records", flush=True)
    return obj.name
