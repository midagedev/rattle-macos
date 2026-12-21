# SPDX-License-Identifier: Apache-2.0
"""Specialize the register-step theorem to M6-o3's named shift instructions."""
import re
import struct
import subprocess

from measure import section


def claims(obj):
    data = obj.read_bytes()
    code = section(data)
    if struct.unpack_from("<I", data, 12)[0] != 1:
        raise ValueError("expected MH_OBJECT")
    # The M6 writer puts __text at address zero and exports _leaf0 there.
    symbols = subprocess.check_output(["nm", "-gU", obj], text=True)
    rows = re.findall(r"^([0-9a-fA-F]+) T _(\w+)$", symbols, re.M)
    offsets = {name: int(addr, 16) for addr, name in rows}
    if len(rows) != len(offsets) or offsets.get("leaf0") != 0:
        raise ValueError("unexpected M6 text symbols")
    reloc = subprocess.check_output(["otool", "-rv", obj], text=True)
    entries = re.findall(r"^([0-9a-fA-F]+)\s+True\s+long\s+True\s+BR26\s+False\s+_run_checks$",
                         reloc, re.M)
    if (not re.search(r"Relocation information \(__TEXT,__text\) 1 entries", reloc)
            or [int(x, 16) for x in entries] != [offsets["main"]]):
        raise ValueError("expected just the entry branch relocation")
    model = ""
    mutations = []
    for i in (*range(12, 18), *range(30, 36)):
        at = offsets[f"leaf{i}"]
        d = 2 if i % 2 else 0
        tail = (0xCB010041, 0xAA0103E0, 0xD65F03C0) if d else (0xD65F03C0,)
        end = at + 4 * (1 + len(tail))
        if (at % 4 or end > len(code)
                or any(at <= addr < end for name, addr in offsets.items() if name != f"leaf{i}")
                or bytes(code[at+4:end]) != struct.pack(f"<{len(tail)}I", *tail)):
            raise ValueError(f"unexpected layout of leaf{i}")
        w, = struct.unpack_from("<I", code, at)
        wide = "true" if i >= 30 else "false"
        op = 8 + (i % 18 - 12) // 2
        bits = 64 if i >= 30 else 32
        name = f"object-{i}"
        model += f"""
pub {name} : {w} ≡ word {wide} {op} 1 0 {d}
{name} = refl

pub leaf-{i} : (regs : ℕ → ℕ) →
    step (decode {w}) regs {d} ≡ shift {bits} {op} (regs 0 % 2 ^ {bits}) (regs 1 % {bits})
leaf-{i} regs = ap (λ ins. step (decode ins) regs {d}) {name} ∙
    (execute {wide} {op} 1 0 {d} 1 regs omega omega omega omega omega).0
"""
        if i in (12, 35):
            flip = 1024 if i == 12 else 1
            mutations.append((f"{name} : {w}", f"{name} : {w ^ flip}", name))
    return model, mutations
