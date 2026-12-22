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
    logic = first.get("logical")
    comparison = "compare" in first
    branch = "select" in first
    # Operator, both Copy operands and return local in the serialized body.
    # The last value gives the byte distance from the ALU/CMP to RET.
    if branch:
        operator, left, right, ret, end = 39, 43, 45, 71, 68
    elif comparison:
        operator, left, right, ret, end = 36, 40, 42, 45, 32
    elif logic is not None:
        operator, left, right, ret, end = 38, 42, 44, 47, (24 if logic else 20)
    elif pair:
        operator, left, right, ret, end = 38, 43, 45, 48, 20
    else:
        operator, left, right, ret, end = 36, None, 45, 55, 20
    mir_op = at + operator
    has_mode = first["minus"] is not None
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
        ("Pages", "item name", first["pos"] + (13 if verdict[first["pos"] + 8] == 255 else 9),
         1, "evidence-0"),
        ("Pages", "MIR width", at + 8, 1, "evidence-0"),
        ("Pages", "MIR operator", mir_op, 1, "evidence-0"),
        ("Pages", "overflow mode" if has_mode else "operand type", mir_op + 1, 1, "evidence-0"),
        ("Pages", "right local" if pair else "MIR literal", at + right, 1, "evidence-0"),
        ("Pages", "return local", at + ret, 1, "evidence-0"),
        ("Image", "execute permission", segment + 60, 4, "valid-image"),
        ("Image", "section offset", segment + 72 + 49, 64, "mapped"),
        ("Image", "symbol type", row + 4, 2, "evidence-0"),
        ("Image", "symbol address", row + 8, 4, "evidence-0"),
        ("Image", "frame save", entry, 1, "evidence-0"),
        ("Image", "stack guard", entry + 16, 1, "evidence-0"),
        ("Image", "trap target", entry + 20, 1, "evidence-0"),
        ("Image", "destination register", op, 1, "evidence-0"),
        ("Image", "source register" if pair else "machine literal", op + (2 if pair else 1), 4, "evidence-0"),
        ("Image", "return register", op + end, 32, "evidence-0"),
        ("Image", "breakpoint", offset(first["trap"]), 32, "evidence-0"),
    ]
    if pair:
        probes.extend([
            ("Pages", "left local", at + left, 1, "evidence-0"),
            ("Image", "second input", entry + (36 if first["bits"] == 64 else 40) + 2, 1, "evidence-0"),
        ])
    if branch:
        probes.extend([
            ("Pages", "branch predicate", at + 48, 1, "evidence-0"),
            ("Pages", "true arm", at + 58, 1, "evidence-0"),
            ("Pages", "false arm", at + 68, 1, "evidence-0"),
            ("Image", "comparison condition", op + 5, 16, "evidence-0"),
            ("Image", "branch polarity", op + 28, 1, "evidence-0"),
            ("Image", "else target", op + 28, 32, "evidence-0"),
            ("Image", "true source", op + 37, 128, "evidence-0"),
            ("Image", "join target", op + 44, 1, "evidence-0"),
            ("Image", "false source", op + 49, 128, "evidence-0"),
        ])
    if comparison:
        probes.extend([
            ("Pages", "Boolean result type", at + 11, 1, "evidence-0"),
            ("Image", "CSET condition", op + 5, 16, "evidence-0"),
            ("Image", "Boolean mask", op + 13, 4, "evidence-0"),
        ])
    if logic is not None:
        probes.append(("Image", "logical operation", op + 3, 32, "evidence-0"))
        if logic:
            probes.append(("Image", "TST operand", op + 6, 1, "evidence-0"))
    # Copy the selected ID over a different record to test global uniqueness.
    # The first record starts after limits, entry ID, unit and list counts.
    if verdict[12] < 255 and 0 < verdict[13] < 255 and first["pos"] != 14:
        probes.append(("Pages", "duplicate item id", 14,
                       verdict[first["pos"]:first["pos"] + 8], "verified-index"))
    if top is not None:
        caller = offset(top["pc"])
        blob = top["payload"]
        second = "second" in top
        twice = top.get("twice", False)
        bl = caller + (36 if second else 32)
        last = caller + 48 if twice else bl
        target = blob + (32 if twice else 30)
        probes.extend([
            ("Pages", "verdict entry ID", 4, 1, "entry-evidence"),
            ("Pages", "entry call target", target, 1, "entry-evidence"),
            ("Pages", "entry literal", target + 17, 1, "entry-evidence"),
            ("Pages", "entry return local", blob + (78 if twice else 68 if second else 57), 1, "entry-evidence"),
            ("Image", "caller trap target", caller + 20, 1, "entry-evidence"),
            ("Image", "caller argument", caller + 28, 32, "entry-evidence"),
            ("Image", "BL displacement", bl, 1, "entry-evidence"),
            ("Image", "BL without link", bl + 3, 128, "entry-evidence"),
            ("Image", "caller frame restore", last + 20, 1, "entry-evidence"),
            ("Image", "caller return", last + 24, 32, "entry-evidence"),
        ])
        if twice:
            probes.extend([
                ("Pages", "first result local", blob + 30, 1, "entry-evidence"),
                ("Pages", "second call target", blob + 60, 1, "entry-evidence"),
                ("Pages", "second call input", blob + 75, 1, "entry-evidence"),
                ("Image", "intermediate mask", bl + 5, 4, "entry-evidence"),
                ("Image", "saved intermediate", bl + 8, 1, "entry-evidence"),
                ("Image", "reloaded intermediate", bl + 12, 1, "entry-evidence"),
                ("Image", "second BL displacement", last, 1, "entry-evidence"),
                ("Image", "second BL without link", last + 3, 128, "entry-evidence"),
                ("Image", "swapped call sites", bl,
                 image[last:last + 4] + image[bl + 4:last] + image[bl:bl + 4], "entry-evidence"),
            ])
        if second:
            probes.extend([
                ("Pages", "second entry literal", blob + 58, 1, "entry-evidence"),
                ("Image", "second literal register", caller + 32, 1, "entry-evidence"),
                ("Image", "second literal value", caller + 32, 32, "entry-evidence"),
                ("Image", "swapped argument moves", caller + 28,
                 image[caller + 32:caller + 36] + image[caller + 28:caller + 32], "entry-evidence"),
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
