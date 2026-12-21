# SPDX-License-Identifier: Apache-2.0
"""Follow the direct internal ABI call, not the external adapter thunk."""
import ctypes
import struct
import subprocess
from fixture import bodies


def read(path):
    body = bodies(path)
    main, a = body("main", 40)
    if a[37] >> 26 != 0b100101 or not a[37] & (1 << 25):
        raise ValueError("expected backward BL")
    target = main + 37*4 + 4*((a[37] & 0x3ffffff) - 2**26)
    mixed, b = body("mixed", 351, target)
    for sequence in (a, b):
        if (sequence[:2] != (0xA9BF7BFD, 0x910003FD) or
                sequence[3:5] != (0xEB1B00DF, 0x5400004A) or
                sequence[5] >> 26 != 5 or sequence[6] != 0x910000DF):
            raise ValueError("unexpected frame or stack guard")
    if a[8:10] != (0xEB3B63FF, 0x5400004A) or a[10] >> 26 != 5:
        raise ValueError("outgoing area guard")
    return main, mixed, a[:5]+(0,)+a[6:10]+(0,)+a[11:], b[:5]+(0,)+b[6:]


def evidence(main, mixed, a, b):
    proof = f"""
pub mixed-call : ({main+37*4} + 4 * ({a[37]} % 2 ^ 26) ≡ {mixed} + 4 * 2 ^ 26)
    × ({a[2]} ≡ 0xD10003A6 + 96 * 1024)
    × ({a[7]} ≡ 0xD10003FF + 208 * 1024)
    × ({b[2]} ≡ 0xD10003A6 + 336 * 1024)
    × ({a[39]} ≡ 0x910003FF + 208 * 1024)
mixed-call = (refl, refl, refl, refl, refl)
"""
    bad = []
    inputs = []
    for i in range(16):
        fetch, save = b[7+2*i:9+2*i]
        if i < 8:
            w = a[11+2*i]
            dst = 6
            read = f"0x9E660006 + {i} * 32"
            proof += f"""
pub vector-{i} : {a[12+2*i]} ≡ 0x9E6700C0 + {i}
vector-{i} = refl
"""
        elif i < 14:
            w = a[27+i-8]
            dst = i-8
            read = f"0xAA0003E6 + {dst} * 65536"
        else:
            w = a[33+2*(i-14)]
            dst = 6
            read = f"0xF94003A6 + {i-12} * 1024"
            proof += f"""
pub outgoing-{i} : {a[34+2*(i-14)]} ≡ 0xF90003E6 + {i-14} * 1024
outgoing-{i} = refl
"""
        if i < 9 or i == 15:
            bits, = struct.unpack("<Q", struct.pack("<d", float(i+1)))
            mov = f"0xD2E00000 + {bits >> 48} * 32 + {dst}"
            inputs.append(f"(literal {w} * 2 ^ 48)")
        else:
            mov = f"0xD2800000 + {42 if i == 14 else i+1} * 32 + {dst}"
            inputs.append(f"(literal {w})")
        proof += f"""
pub slot-{i} : ({w} ≡ {mov}) × ({fetch} ≡ {read})
    × ({save} ≡ 0xF80003A6 + (512 - (24 + 8 * {i})) * 4096)
slot-{i} = (refl, refl, refl)
"""
        if i in (7, 8, 15):
            bad.append((f"({fetch} ≡ {read})", f"({fetch ^ 32} ≡ {read})", f"slot-{i}"))
    stream = "0"
    for i in reversed(range(16)):
        stream = f"cond (ltb i {i+1}) {inputs[i]} ({stream})"
    proof += f"""
abbrev pub inputs : ℕ → ℕ
inputs i = {stream}

pub decoded-mixed : (sp parent link : ℕ) (m : Bytes) →
    352 ≤ sp → sp % 16 ≡ 0 → outgoing sp 2 ≤ 2 ^ 64 →
    let stacked = store 8 (store 8 m (sp + unsigned-offset {a[34]}) {inputs[14]})
                               (sp + unsigned-offset {a[36]}) {inputs[15]} in
    let out = save-mixed 16 (sp - 16) inputs (tail-args inputs) (enter sp parent link stacked) in
    (load 8 out (local (sp - 16) 7) ≡ 0x4020000000000000)
    × (load 8 out (local (sp - 16) 8) ≡ 0x4022000000000000)
    × (load 8 out (local (sp - 16) 14) ≡ 42)
    × (load 8 out (local (sp - 16) 15) ≡ 0x4030000000000000)
unfolding pack
decoded-mixed sp parent link m room aligned limit =
    let stacked = pack 2 sp (tail-args inputs) m in
    let current = enter sp parent link stacked in
    let fact = mixed-locals 16 2 sp inputs inputs (tail-args inputs) m current
        omega omega aligned limit (λ i valid. refl) (λ i valid. refl)
        (λ p low high. intact sp parent link stacked omega p low) in
    (fact 7 omega omega, fact 8 omega omega, fact 14 omega omega, fact 15 omega omega)
"""
    bad.append(("15) ≡ 0x4030000000000000", "15) ≡ 0x4022000000000000", "decoded-mixed"))
    return proof, bad


# FMOV D0,X6 through UBFX X6,X6,#0,#8. Guard before executing words.
PREDICATE = (0x9E6700C0, 0x9E670061, 0x1E612000, 0xDA9F73F0, 0xD500405F,
             0xBA000609, 0x1A9F07F1, 0xB3401E26, 0x1A9F77F1, 0xB3401E23,
             0xAA0300C6, 0xEA0600DF, 0xD3401CC6)


def native_predicate(root, body):
    words = body[41:54]
    if words != PREDICATE:
        raise ValueError("review floating comparison sequence")
    asm = [".text", ".globl _predicate", "_predicate:", "mov x6,x0", "mov x3,x1"]
    asm.extend(f".long {w}" for w in words)
    asm += ["mov x0,x6", "ret"]
    (root/"predicate.s").write_text("\n".join(asm)+"\n")
    subprocess.run(["clang", "-arch", "arm64", "-dynamiclib", "predicate.s",
                    "-o", "predicate.dylib"], cwd=root, check=True)
    lib = ctypes.CDLL(str(root/"predicate.dylib"))
    lib.predicate.argtypes = [ctypes.c_uint64, ctypes.c_uint64]
    lib.predicate.restype = ctypes.c_uint64
    numbers = [0., -0., 1., -1., 2., 9., 16., float("inf"), float("-inf"), float("nan")]
    inputs = [(x, struct.unpack("<Q", struct.pack("<d", x))[0]) for x in numbers]
    for x, a in inputs:
        for y, b in inputs:
            if lib.predicate(a, b) != int(x != y):
                raise ValueError((x, y))
    print(f"Checked {len(inputs)**2} native comparisons including qNaN and signed zeros")
