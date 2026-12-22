# SPDX-License-Identifier: Apache-2.0
"""Locate the instruction words emitted for the M6-native fixtures."""
import re
import struct
import subprocess


def pair(label, width, a, b, n):
    return f"""
pub {label} : (regs : ℕ → ℕ) → through {a} {b} regs ≡ count_trailing_zeros {width} (regs {n})
{label} = bridge {width} {a} {b} {n} (refl, refl, refl, refl)
"""


def inspect(obj, code, words):
    symbols = subprocess.check_output(["nm", "-n", obj], text=True)
    claims = ""
    for width in (32, 64):
        for kind, ops in [("clz", ["clz"]), ("ctz", ["rbit", "clz"]), ("swap", ["rev"])]:
            name = f"{kind}{width}"
            offsets = re.findall(r"^([0-9a-fA-F]+) [Tt] app::" + name + "$", symbols, re.M)
            entry, = [int(a, 16) for a in offsets if code.startswith(bytes.fromhex("fd7bbfa9"), int(a, 16))]
            body = []
            for offset in range(entry, entry+512, 4):
                w, = struct.unpack_from("<I", code, offset)
                if w == 0xD65F03C0:
                    break
                body.append(w)
            else:
                raise ValueError(f"missing return in {name}")
            indices = [i for i, w in enumerate(body) if w & 0x7FFF0000 == 0x5AC00000]
            if not indices or indices != list(range(indices[0], indices[0]+len(ops))):
                raise ValueError((name, indices))
            for index, (op, i) in enumerate(zip(ops, indices)):
                w = body[i]
                d, n = w % 32, w >> 5 & 31
                # The first reads the argument, a second one the first result.
                source = body[indices[0]] % 32 if index else 0
                if n != source or d > 17:
                    raise ValueError((name, "review argument and scratch mapping", d, n))
                opcode, expected = words[width, op, d, n]
                if expected != w:
                    raise ValueError((name, op, w, expected))
                label = f"object-{name}-{op}"
                claims += f"""
pub {label} : word {int(width == 64)} {opcode} {d} {n} ≡ {w}
{label} = refl
"""
            if kind == "ctz":
                a, b = (body[i] for i in indices)
                claims += pair(f"paired-{name}", width, a, b, a >> 5 & 31)
            print(name, *(hex(body[i]) for i in indices))
    return claims
