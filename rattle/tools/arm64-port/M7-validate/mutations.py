# SPDX-License-Identifier: Apache-2.0
"""Corrupt the raw page inputs after the file and checksum checks."""
import struct
import subprocess

from coverage_pages import pages_source


def mutations(src, command, verdict, image, first):
    # Locate the actual __TEXT in the same restricted layout as Machine.
    segment = 32 + struct.unpack_from("<I", image, 36)[0]
    vm, _, file, size = struct.unpack_from("<4Q", image, segment + 24)

    def offset(address):
        if not vm <= address <= vm + size - 4:
            raise ValueError("address outside __TEXT")
        return file + address - vm

    entry = offset(first["pc"])
    at = first["payload"]
    command_at = 32
    for _ in range(6):
        command_at += struct.unpack_from("<I", image, command_at + 4)[0]
    if struct.unpack_from("<I", image, command_at)[0] != 2:
        raise ValueError("expected LC_SYMTAB in the seventh command")
    table = struct.unpack_from("<I", image, command_at + 8)[0]
    row = table + 16 * first["row"]
    op = entry + (40 if first["bits"] == 64 else 44)
    probes = [
        ("Pages", "MIR unit count", 12, 1, "verified-index"),
        ("Pages", "record extent", at - 4, 1, "verified-index"),
        ("Pages", "item id", first["pos"], 1, "evidence-0"),
        ("Pages", "item name", first["pos"] + 9, 1, "evidence-0"),
        ("Pages", "MIR width", at + 8, 1, "evidence-0"),
        ("Pages", "MIR operator", at + 36, 1, "evidence-0"),
        ("Pages", "overflow mode", at + 37, 1, "evidence-0"),
        ("Pages", "MIR literal", at + 45, 1, "evidence-0"),
        ("Pages", "return local", at + 55, 1, "evidence-0"),
        ("Image", "execute permission", segment + 60, 4, "valid-image"),
        ("Image", "section offset", segment + 72 + 49, 64, "mapped"),
        ("Image", "symbol type", row + 4, 2, "evidence-0"),
        ("Image", "symbol address", row + 8, 4, "evidence-0"),
        ("Image", "frame save", entry, 1, "evidence-0"),
        ("Image", "stack guard", entry + 16, 1, "evidence-0"),
        ("Image", "trap target", entry + 20, 1, "evidence-0"),
        ("Image", "destination register", op, 1, "evidence-0"),
        ("Image", "machine literal", op + 1, 4, "evidence-0"),
        ("Image", "return register", op + 20, 32, "evidence-0"),
        ("Image", "breakpoint", offset(first["trap"]), 32, "evidence-0"),
    ]
    # Copy the selected ID over a different record to test global uniqueness.
    # The first record starts after limits, entry ID, unit and list counts.
    if verdict[12] < 255 and 0 < verdict[13] < 255 and first["pos"] != 14:
        probes.append(("Pages", "duplicate item id", 14,
                       verdict[first["pos"]:first["pos"] + 8], "verified-index"))
    for module, label, pos, mask, theorem in probes:
        path = src / (module + ".antt")
        data = verdict if module == "Pages" else image
        changed = bytearray(data)
        if isinstance(mask, bytes):
            changed[pos:pos+len(mask)] = mask
        else:
            changed[pos] ^= mask
        if changed == data:
            raise ValueError(f"empty mutation for {label}")
        try:
            path.write_text(pages_source(changed))
            cmd = command
            if theorem in ("verified-index", "evidence-0"):
                cmd = [*command[:-1], "--no-advice", src / "Lib.antt"]
            p = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if p.returncode != 1 or not any(
                    "TypeMismatch:" in line and f"in `{theorem}`" in line for line in p.stdout.splitlines()):
                raise ValueError(f"expected {theorem} to reject {label}\n{p.stdout[:2300]}")
        finally:
            path.write_text(pages_source(data))
        print("Rejected changed", label, flush=True)
    return len(probes)
