# SPDX-License-Identifier: Apache-2.0
"""Match each stack guard and its actual overflow target."""
import ctypes
import re
import struct
import subprocess
from fixture import section


def read(path, words):
    main, child, _, _ = words
    symbols = subprocess.check_output(["nm", "-n", path], text=True)
    base, = re.findall(r"^([0-9a-fA-F]+) [Tt] app::main\.thunk$", symbols, re.M)
    addr, = re.findall(r"^([0-9a-fA-F]+) [Tt] _overflow$", symbols, re.M)
    trap = int(addr, 16) - int(base, 16) + main
    code = section(path.read_bytes())
    if trap < 0 or trap % 4:
        raise ValueError("unaligned trap")
    brk, = struct.unpack_from("<I", code, trap)
    sites = []
    for offset in [main+12, main+32, child+12]:
        cmp, ge, jump = struct.unpack_from("<III", code, offset)
        if cmp != (0xEB3B63FF if offset == main+32 else 0xEB1B00DF) or ge != 0x5400004A:
            raise ValueError("review CMP/B.GE")
        sites.append((offset+4, cmp, ge, jump))
    return trap, brk, sites


def evidence(words, guards):
    _, _, a, b = words
    trap, brk, sites = guards
    model = ""
    bad = []
    for i, (pc, cmp, ge, jump) in enumerate(sites):
        label = f"guard-{i}"
        claim = f"trap-target {pc} {ge} {jump} {trap} {brk}"
        model += f"""
pub {label} : {claim}
{label} = (refl, refl, refl, refl, refl, refl)
"""
        broken = [ge ^ 1, jump ^ 1, brk ^ 32]
        bad.append((claim, claim.replace(str([ge, jump, brk][i]), str(broken[i])), label))
    outgoing = 112 + ((a[7] >> 10) & 4095)
    depth = outgoing + 16 + ((b[2] >> 10) & 4095)
    model += f"""
pub cutoffs : (start limit : ℕ) → {depth} ≤ start → start < 2 ^ 63 → limit < 2 ^ 63 →
    let result = guard-result start limit {a[2]} {a[7]} {b[2]} in
    (start < limit + 112 → result ≡ 1)
    × (limit + 112 ≤ start → start < limit + {outgoing} → result ≡ 2)
    × (limit + {outgoing} ≤ start → start < limit + {depth} → result ≡ 3)
    × (limit + {depth} ≤ start → result ≡ 0)
cutoffs start limit = classify start limit {a[2]} {a[7]} {b[2]}
"""
    bad.append((f"limit + {depth} ≤ start → result ≡ 0",
                f"limit + {depth-16} ≤ start → result ≡ 0", "cutoffs"))
    return model, bad


def native(root, guards):
    # Keep the real SP. Use the same CMP and B.GE with three X27 limits.
    # Return the decision in X0 instead of raising a process-wide SIGTRAP.
    asm = [".text", ".globl _guardprobe", "_guardprobe:"]
    for _, cmp, ge, _ in guards[2]:
        for limit in ("add x27,sp,#16", "mov x27,sp", "sub x27,sp,#16"):
            asm += ["mov x9,x27", "mov x6,sp", limit, "mov x0,#1",
                    f".long {cmp}", f".long {ge}", "mov x0,#0", "mov x27,x9", "ret", ".balign 64"]
    (root/"guard.s").write_text("\n".join(asm)+"\n")
    subprocess.run(["clang", "-arch", "arm64", "-dynamiclib", "guard.s",
                    "-o", "guard.dylib"], cwd=root, check=True)
    library = ctypes.CDLL(str(root/"guard.dylib"))
    base = ctypes.cast(library.guardprobe, ctypes.c_void_p).value
    fn = ctypes.CFUNCTYPE(ctypes.c_uint64)
    for i in range(9):
        if fn(base + i*64)() != int(i % 3 != 0):
            raise ValueError(("stack guard", i))
    print("Checked all three guard predicates below, at and above the limit")
