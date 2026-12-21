# SPDX-License-Identifier: Apache-2.0
"""Check baseline indirect argument passing and direct aggregate results."""
from fixture import bodies
from pair import exercise


def evidence(root, obj, runtime):
    words = read(obj)
    if words != read(root/"app"):
        raise ValueError("address projection differs after linking")
    main = words[0]
    claims, bad, offsets = generate(*words)
    exercise(root, obj, runtime, [(main+4*i, code) for i, code in offsets])
    print("Checked address.rt object, executable and exit codes 42, 81 and 82")
    bad += [
        ("(cond (eqb i 5) 4 5)", "(cond (eqb i 5) 4 4)", "result-distinct"),
        ("(bank (result-reg n))\n\npub received", "(bank (result-reg 0))\n\npub received", "received"),
        ("copy-words n (load 8 placed dst) dst placed", "copy-words n (load 8 placed (dst + 8)) dst placed", "address-word"),
        ("(load 8 prev (src + 8 * n))\n\npub copy-above", "(load 8 prev (src + 4 * n))\n\npub copy-above", "copy-above"),
        ("let moved = edit bank 6 (bank 2)", "let moved = edit bank 6 (bank 6)", "take-two-result"),
    ]
    return claims, bad


def read(path):
    body = bodies(path)
    main, a = body("main", 18)
    child, b = body("select", 29)
    for seq in (a, b):
        if (seq[:2] != (0xA9BF7BFD, 0x910003FD) or seq[3:5] != (0xEB1B00DF, 0x5400004A)
                or seq[5] >> 26 != 5 or seq[6] != 0x910000DF):
            raise ValueError("unexpected frame")
    if a[14] >> 26 != 37 or not a[14] & (1 << 25):
        raise ValueError("expected backward BL")
    return main, child, a[:5]+(0,)+a[6:], b[:5]+(0,)+b[6:]


def generate(main, child, a, b):
    if (a[2] != 0xD10283A6 or b[2] != 0xD10203A6 or a[13] != 0xD10103A0
            or b[7] != 0xAA0003E6 or a[16] != 0xAA0203E6
            or b[26:] != (0x910003BF, 0xA8C17BFD, 0xD65F03C0)):
        raise ValueError("review frame, SUB, MOV or return")
    for j, value in enumerate((6, 28, 42)):
        if a[7+2*j] != 0xD2800006 + 32*value or b[10+2*j] != 0xF9400026 + j*1024:
            raise ValueError("unexpected initializer or indirect load")
    claims = f"""
pub indirect-call : ({main+14*4} + 4 * ({a[14]} % 2 ^ 26) ≡ {child} + 4 * 2 ^ 26)
    × ({a[13]} % 32 ≡ {b[7]} / 65536 % 32)
    × ({b[9]} % 32 ≡ {b[10]} / 32 % 32)
    × ({b[24]} % 32 ≡ result-reg 0)
    × ({b[25]} % 32 ≡ result-reg 1)
    × ({a[16]} / 65536 % 32 ≡ result-reg 1)
indirect-call = (refl, refl, refl, refl, refl, refl)
"""
    # Normalize frame-relative LDUR/STUR operands to caller FP−64 and child FP−72.
    caller = {8: 0, 10: 8, 12: 16, 15: 24, 17: 32}
    callee = {8: 32, 9: 32, 11: 32, 13: 40, 15: 48,
              16: 48, 17: 8, 18: 32, 19: 0, 20: 8, 21: 16,
              22: 0, 23: 24, 24: 16, 25: 24}
    for side, words, depth, slots in (("parent", a, 64, caller), ("child", b, 72, callee)):
        for i, slot in slots.items():
            reg = {9: 1, 25: 2}.get(i, 6)
            load = side == "child" and (i == 9 or i in (16, 18, 20, 22, 24, 25))
            opcode = 0xF84003A0 if load else 0xF80003A0
            w = words[i]
            if w & ~0x1FF000 != opcode + reg:
                raise ValueError(("unexpected frame access", side, i))
            claims += f"""
pub {side}-at-{i} : (fp : ℕ) → {depth} ≤ fp →
    fp - (512 - {w} / 4096 % 512) ≡ fp - {depth} + {slot}
{side}-at-{i} fp room = omega
"""
    claims += f"""
abbrev pub transfer : Bytes → ℕ → ℕ → ℕ → (ℕ → ℕ) → Bytes
transfer m src base dst regs =
    let x0 = edit regs ({a[13]} % 32) src in
    let x6 = edit x0 ({b[7]} % 32) (x0 ({b[7]} / 65536 % 32)) in
    let ptr = store 8 m (base + 32) (x6 ({b[8]} % 32)) in
    let x1 = edit x6 ({b[9]} % 32) (load 8 ptr (base + 32)) in
"""
    prev = "ptr"
    for j in range(3):
        w = b[10+2*j]
        claims += f"""    let part{j} = load 8 {prev} (x1 ({w} / 32 % 32) + unsigned-offset {w}) in
    let m{j} = store 8 {prev} (base + 32 + 8 * {j}) part{j} in
"""
        prev = f"m{j}"
    claims += f"""    let out = rearrange m2 base in
    let lo = edit regs ({b[24]} % 32) (load 8 out (base + 16)) in
    let pair = edit lo ({b[25]} % 32) (load 8 out (base + 24)) in
    let hi = leave {b[26]} {b[27]} (edit pair 29 (base + 72)) out in
    let saved = store 8 out dst (hi ({a[15]} % 32)) in
    let moved = edit hi ({a[16]} % 32) (hi ({a[16]} / 65536 % 32)) in
    store 8 saved (dst + 8) (moved ({a[17]} % 32))

pub select-epilogue : (regs : ℕ → ℕ) (m : Bytes) →
    ({b[26]} + 0 ≡ 0x910003BF) × ({b[27]} + 0 ≡ 0xA8C17BFD) × ({b[28]} + 0 ≡ 0xD65F03C0)
    × ((i : ℕ) → i < 29 → leave {b[26]} {b[27]} regs m i ≡ regs i)
select-epilogue regs m =
    (refl, refl, refl, preserve-results {b[26]} {b[27]} regs m refl refl refl refl)

pub select-resumes : (sp start : ℕ) (regs : ℕ → ℕ) (m : Bytes) →
    144 ≤ sp → sp + 176 ≤ 2 ^ 64 → start + {main+15*4} < 2 ^ 64 →
    let parent = sp + immediate {a[2]} in
    let src = parent - immediate {a[13]} in
    let link = start + {main+15*4} in
    let frame = enter sp parent link m in
    let out = select-home frame src (sp - 16 - 72) in
    let before = edit regs 29 (sp - 16 - 72 + 72) in
    let result = leave {b[26]} {b[27]} before out in
    (result 31 ≡ sp) × (result 29 ≡ parent)
    × (result ({b[28]} / 32 % 32) ≡ link)
    × (result 6 ≡ regs 6) × (result 2 ≡ regs 2)
select-resumes sp start regs m room limit code =
    let parent = sp + immediate {a[2]} in
    let src = parent - immediate {a[13]} in
    let link = start + {main+15*4} in
    let frame = enter sp parent link m in
    let out = select-home frame src (sp - 16 - 72) in
    let saved = select-record m src sp parent link room omega code in
    let fp : sp - 16 - 72 + 72 + 0 ≡ sp - 16 = omega in
    (omega, read-at out (sp - 16 - 72 + 72 + 0) (sp - 16) parent fp saved.0,
     read-at out (sp - 16 - 72 + 72 + 0 + 8) (sp - 16 + 8) link omega saved.1,
     refl, refl)

pub indirect-projection : (m : Bytes) (src base dst : ℕ) (regs : ℕ → ℕ) →
    transfer m src base dst regs ≡ select-pair m src base dst regs
unfolding copy-words
indirect-projection m src base dst regs = refl

pub indirect-values : (sp link : ℕ) (regs : ℕ → ℕ) (m : Bytes) →
    144 ≤ sp → sp + 176 ≤ 2 ^ 64 →
    let parent = sp + immediate {a[2]} in
    let src = parent - immediate {a[13]} in
    let base = sp - 16 - 72 in
    let source = triple m src (movz {a[7]}) (movz {a[9]}) (movz {a[11]}) in
    let out = transfer (enter sp parent link source) src base (src + 24) regs in
    (load 8 out (src + 24) ≡ 42) × (load 8 out (src + 24 + 8) ≡ 6)
indirect-values sp link regs m room limit =
    let parent = sp + immediate {a[2]} in
    let src = parent - immediate {a[13]} in
    let base = sp - 16 - 72 in
    let source = triple m src 6 28 42 in
    let frame = enter sp parent link source in
    let values = triple-fields m src 6 28 42 omega omega omega in
    let first = read_same 8 source frame src (λ p low high. intact sp parent link source omega p omega) ∙ values.0 in
    let last = read_same 8 source frame (src + 16) (λ p low high. intact sp parent link source omega p omega) ∙ values.2 in
    rw (indirect-projection frame src base (src + 24) regs)
        (selected frame src base (src + 24) 6 42 regs omega omega omega first last omega omega)
"""
    bad = [
        (f"let hi = leave {b[26]} {b[27]}",
         f"let hi = leave {b[26]} {b[27]-29+6}", "indirect-projection"),
        (f"let hi = leave {b[26]} {b[27]}",
         f"let hi = leave {b[26]} {b[27]-(30-2)*1024}", "indirect-projection"),
        (f"result ({b[28]} / 32 % 32)", f"result ({b[28]-32} / 32 % 32)", "select-resumes"),
        (f"let result = leave {b[26]} {b[27]}",
         f"let result = leave {b[26]} {b[27]-32768}", "select-resumes"),
        (f"512 - {b[19]} / 4096", f"512 - {b[19]+4096} / 4096", "child-at-19"),
        (f"x1 ({b[14]} / 32 % 32)", f"x1 ({b[14]+32} / 32 % 32)", "indirect-projection"),
        (f"hi ({a[16]} / 65536 % 32)", f"hi ({a[16]+65536} / 65536 % 32)", "indirect-projection"),
        ("(load 8 out (src + 24) ≡ 42)", "(load 8 out (src + 24) ≡ 6)", "indirect-values"),
    ]
    return claims, bad, [(7, 81), (11, 82)]
