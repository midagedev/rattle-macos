# SPDX-License-Identifier: Apache-2.0
"""Read the scalar-call projection from the object and signed executable."""
import re
import struct
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "M7-writes"))
from measure import section


def read(path):
    symbols = subprocess.check_output(["nm", "-n", path], text=True)
    headers = subprocess.check_output(["otool", "-l", path], text=True)
    base, = re.findall(r"sectname __text\s+segname __TEXT\s+addr (0x[0-9a-fA-F]+)", headers)
    code = section(path.read_bytes())

    def body(name, count):
        addr, = re.findall(r"^([a-fA-F0-9]+) [Tt] app::"+name+r"\.thunk$", symbols, re.M)
        offset = int(addr, 16) - int(base, 16)
        if offset < 0 or offset % 4:
            raise ValueError(offset)
        return offset, struct.unpack_from(f"<{count}I", code, offset)

    main, a = body("main", 27)
    nine, b = body("nine", 25)
    for words in (a, b):
        if (words[:2] != (0xA9BF7BFD, 0x910003FD) or
                words[3:5] != (0xEB1B00DF, 0x5400004A) or
                words[5] >> 26 != 5 or words[6] != 0x910000DF):
            raise ValueError("review FP/LR save and guard")
    if a[8:10] != (0xEB3B63FF, 0x5400004A) or a[10] >> 26 != 5:
        raise ValueError("review outgoing guard")
    return main, nine, a[:5]+(0,)+a[6:10]+(0,)+a[11:], b[:5]+(0,)+b[6:]


def evidence(main, nine, a, b):
    # Ignore overflow branch targets only. BL is a resolved negative offset.
    result = f"""
pub linked-call : ({a[23]} / 2 ^ 26 ≡ 37)
    × ({main+23*4} + 4 * ({a[23]} % 2 ^ 26) ≡ {nine} + 4 * 2 ^ 26)
linked-call = (refl, refl)

pub frames : ({a[2]} ≡ 0xD10003A6 + 96 * 1024)
    × ({a[7]} ≡ 0xD10003FF + 96 * 1024)
    × ({b[2]} ≡ 0xD10003A6 + 224 * 1024)
    × ({a[25]} ≡ 0x910003FF + 96 * 1024)
    × ({a[24]} + 0 ≡ 0xF81E03A6) × ({a[26]} + 0 ≡ 0xF85E03A6)
frames = (refl, refl, refl, refl, refl, refl)
"""
    mutations = []
    for i in range(9):
        arg = a[11+i] if i < 6 else a[17+2*(i-6)]
        value = i+1 if i < 8 else 42
        read, save = b[7+2*i:9+2*i]
        if i < 6:
            src = f"0xAA0003E6 + {i} * 65536"
        else:
            src = f"0xF94003A6 + {i-4} * 1024"
            store = a[18+2*(i-6)]
            result += f"""
pub stack-{i} : ({store} ≡ 0xF90003E6 + {i-6} * 1024)
    × ((sp : ℕ) → 16 ≤ sp → sp + unsigned-offset {store} ≡
        sp - 16 + unsigned-offset {read})
stack-{i} = (refl, λ sp room. omega)
"""
            if i == 8:
                mutations.append((f"sp + unsigned-offset {store}", f"sp + unsigned-offset {store-1024}", "stack-8"))
        result += f"""
pub transfer-{i} : ({arg} ≡ 0xD2800000 + {value} * 32 + {min(6,i)})
    × ({read} ≡ {src}) × ({save} % 4096 ≡ 0x3A6) × ({save} / 2 ^ 21 ≡ 0xF8000000 / 2 ^ 21)
    × ((fp : ℕ) → fp - (512 - {save} / 4096 % 512) ≡ local fp {i})
transfer-{i} = (refl, refl, refl, refl, λ fp. omega)
"""
        if i == 5:
            mutations.append((f"({read} ≡ {src})", f"({read-65536} ≡ {src})", "transfer-5"))
        if i == 7:
            mutations.append((f"512 - {save} / 4096", f"512 - {save+32768} / 4096", "transfer-7"))
    return result, mutations
