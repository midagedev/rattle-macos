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
    model = """
-- MOV Wd,Wm clears high bits. MOV Xd,Xm copies the result.
abbrev pub mov-reg : ℕ → (ℕ → ℕ) → ℕ → ℕ
mov-reg w regs j =
    let v = regs (w / 65536 % 32) in
    cond (eqb j (w % 32)) (cond (eqb (w / 2147483648) 1) v (v % 2 ^ 32)) (regs j)
"""
    mutations = []
    sources = {53: (64, 8), 54: (64, 9), 62: (32, 8), 63: (32, 9)}
    for i in (*range(12, 18), *range(30, 36), *sources):
        at = offsets[f"leaf{i}"]
        d = 2 if i % 2 else 0
        tail = (0xCB010041, 0xAA0103E0, 0xD65F03C0) if d else (0xD65F03C0,)
        bits = 64 if i >= 30 else 32
        op = 8 + (i % 18 - 12) // 2
        prefix = ()
        if i in sources:
            bits, op = sources[i]
            d = 2
            prefix = (0x2A0003E0, 0x2A0103E1) if bits == 32 else ()
            tail = (0xAA0203E3, 0xAA0303E0, 0xD65F03C0)
        site = at + 4*len(prefix)
        end = site + 4*(1 + len(tail))
        if (at % 4 or end > len(code)
                or any(at <= addr < end for name, addr in offsets.items() if name != f"leaf{i}")
                or bytes(code[at:site]) != struct.pack(f"<{len(prefix)}I", *prefix)
                or bytes(code[site+4:end]) != struct.pack(f"<{len(tail)}I", *tail)):
            raise ValueError(f"unexpected layout of leaf{i}")
        w, = struct.unpack_from("<I", code, site)
        wide = "true" if bits == 64 else "false"
        name = f"object-{i}"
        model += f"""
pub {name} : {w} ≡ word {wide} {op} 1 0 {d}
{name} = refl

pub leaf-{i} : (regs : ℕ → ℕ) →
    step (decode {w}) regs {d} ≡ shift {bits} {op} (regs 0 % 2 ^ {bits}) (regs 1 % {bits})
leaf-{i} regs = ap (λ ins. step (decode ins) regs {d}) {name} ∙
    (execute {wide} {op} 1 0 {d} 1 regs omega omega omega omega omega).0
"""
        if i in sources:
            inputs = f"(mov-reg {prefix[1]} (mov-reg {prefix[0]} regs))" if prefix else "regs"
            model += f"""
pub return-{i} : (regs : ℕ → ℕ) →
    mov-reg {tail[1]} (mov-reg {tail[0]} (step (decode {w}) {inputs})) 0
    ≡ shift {bits} {op} (regs 0 % 2 ^ {bits}) (regs 1 % {bits})
return-{i} regs = leaf-{i} {inputs} ∙ grind
"""
            if i in (54, 62):
                old = f"mov-reg {tail[1]} (mov-reg {tail[0]} (step (decode {w})"
                mutations.append((old, old.replace(str(tail[1]), str(tail[1] ^ 131072)), f"return-{i}"))
        if i in (12, 35):
            flip = 1024 if i == 12 else 1
            mutations.append((f"{name} : {w}", f"{name} : {w ^ flip}", name))
    model += """
-- A shift by zero uses the same unsigned bitfield word for LSL and LSR.
-- The equality with the entire encoding restricts the decoder to aliases.
abbrev pub alias-word : ℕ → ℕ → ℕ → ℕ
alias-word b op k =
    let prefix = cond (eqb op 10) 0x13000000 0x53000000 in
    let wide = cond (eqb b 64) 0x80400000 0 in
    let r = cond (eqb op 8) ((b - k) % b) k in
    let s = cond (eqb op 8) (b - 1 - k) (b - 1) in
    prefix + wide + r * 65536 + s * 1024

abbrev pub alias-step : ℕ → ℕ → ℕ
alias-step w x =
    let b = cond (eqb (w / 2147483648) 1) 64 32 in
    let r = w / 65536 % 64 in
    let s = w / 1024 % 64 in
    let v = x % 2 ^ b in
    cond (ltb s (b - 1)) (shift b 8 v (b - r))
        (cond (eqb (w / 1073741824 % 2) 0) (shift b 10 v r) (shift b 9 v r))
"""
    for i in range(128, 176):
        w, ret = struct.unpack_from("<II", code, offsets[f"leaf{i}"])
        if ret != 0xd65f03c0:
            raise ValueError(f"missing RET in {i}")
        b = 32 if i < 152 else 64
        op = 8 + ((i - 128) // 8) % 3
        k = (0, 1, 31, 32, 33, 63, 64, 65)[i % 8]
        name = f"alias-{i}"
        proof = "omega" if op == 8 and k % b == 0 else "refl"
        model += f"""
pub {name} : {w} ≡ alias-word {b} {op} ({k} % {b})
{name} = refl

pub result-{i} : (x : ℕ) →
    alias-step {w} x ≡ shift {b} {op} (x % 2 ^ {b}) ({k} % {b})
result-{i} x = {proof}
"""
        if i in (129, 138, 175):
            mutations.append((f"{name} : {w}", f"{name} : {w ^ 65536}", name))
    return model, mutations
