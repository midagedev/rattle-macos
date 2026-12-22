# SPDX-License-Identifier: Apache-2.0
"""Corrupt the raw page inputs after the file and checksum checks."""
import struct
import subprocess

from boundary import checksum
from coverage_pages import pages_source


def mutations(src, command, verdict, image, first, top=None):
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
    pair = first["literal"] is None
    mir_op = at + (38 if pair else 36)
    if pair:
        op = entry + (52 if first["bits"] == 64 else 60)
    else:
        op = entry + (40 if first["bits"] == 64 else 44)
    probes = [
        ("Pages", "outer checksum", len(verdict) - 1, 1, "verified-sum"),
        ("Pages", "nested checksum", len(verdict) - 24, 1, "verified-sum"),
        ("Pages", "MIR unit count", 12, 1, "verified-index"),
        ("Pages", "record extent", at - 4, 1, "verified-index"),
        ("Pages", "item id", first["pos"], 1, "evidence-0"),
        ("Pages", "item name", first["pos"] + 9, 1, "evidence-0"),
        ("Pages", "MIR width", at + 8, 1, "evidence-0"),
        ("Pages", "MIR operator", mir_op, 1, "evidence-0"),
        ("Pages", "overflow mode", mir_op + 1, 1, "evidence-0"),
        ("Pages", "right local" if pair else "MIR literal", at + 45, 1, "evidence-0"),
        ("Pages", "return local", at + (48 if pair else 55), 1, "evidence-0"),
        ("Image", "execute permission", segment + 60, 4, "valid-image"),
        ("Image", "section offset", segment + 72 + 49, 64, "mapped"),
        ("Image", "symbol type", row + 4, 2, "evidence-0"),
        ("Image", "symbol address", row + 8, 4, "evidence-0"),
        ("Image", "frame save", entry, 1, "evidence-0"),
        ("Image", "stack guard", entry + 16, 1, "evidence-0"),
        ("Image", "trap target", entry + 20, 1, "evidence-0"),
        ("Image", "destination register", op, 1, "evidence-0"),
        ("Image", "source register" if pair else "machine literal", op + (2 if pair else 1), 4, "evidence-0"),
        ("Image", "return register", op + 20, 32, "evidence-0"),
        ("Image", "breakpoint", offset(first["trap"]), 32, "evidence-0"),
    ]
    if pair:
        probes.extend([
            ("Pages", "left local", at + 43, 1, "evidence-0"),
            ("Image", "second input", entry + (36 if first["bits"] == 64 else 40) + 2, 1, "evidence-0"),
        ])
    # Copy the selected ID over a different record to test global uniqueness.
    # The first record starts after limits, entry ID, unit and list counts.
    if verdict[12] < 255 and 0 < verdict[13] < 255 and first["pos"] != 14:
        probes.append(("Pages", "duplicate item id", 14,
                       verdict[first["pos"]:first["pos"] + 8], "verified-index"))
    if top is not None:
        caller = offset(top["pc"])
        blob = top["payload"]
        probes.extend([
            ("Pages", "verdict entry ID", 4, 1, "entry-evidence"),
            ("Pages", "entry call target", blob + 30, 1, "entry-evidence"),
            ("Pages", "entry literal", blob + 47, 1, "entry-evidence"),
            ("Pages", "entry return local", blob + 57, 1, "entry-evidence"),
            ("Image", "caller trap target", caller + 20, 1, "entry-evidence"),
            ("Image", "caller argument", caller + 28, 32, "entry-evidence"),
            ("Image", "BL displacement", caller + 32, 1, "entry-evidence"),
            ("Image", "BL without link", caller + 35, 128, "entry-evidence"),
            ("Image", "caller frame restore", caller + 52, 1, "entry-evidence"),
            ("Image", "caller return", caller + 56, 32, "entry-evidence"),
        ])
    for module, label, pos, mask, theorem in probes:
        path = src / (module + ".antt")
        data = verdict if module == "Pages" else image
        changed = bytearray(data)
        if isinstance(mask, bytes):
            changed[pos:pos+len(mask)] = mask
        else:
            changed[pos] ^= mask
        # Keep the envelope valid when testing a different invariant. The
        # nested checksum control must also pass the outer checksum.
        if module == "Pages" and label != "outer checksum":
            changed[-8:] = checksum(changed[:-8])
        if changed == data:
            raise ValueError(f"empty mutation for {label}")
        try:
            path.write_text(pages_source(changed))
            cmd = command
            if theorem == "verified-sum":
                cmd = [*command[:-1], "--no-advice", src / "Integrity.antt"]
            elif theorem in ("verified-index", "evidence-0", "entry-evidence"):
                cmd = [*command[:-1], "--no-advice", src / "Lib.antt"]
            p = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if p.returncode != 1 or not any(
                    "TypeMismatch:" in line and f"in `{theorem}`" in line for line in p.stdout.splitlines()):
                raise ValueError(f"expected {theorem} to reject {label}\n{p.stdout[:2300]}")
        finally:
            path.write_text(pages_source(data))
        print("Rejected changed", label, flush=True)
    return len(probes)
