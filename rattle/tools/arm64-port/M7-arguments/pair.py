# SPDX-License-Identifier: Apache-2.0
"""Check the register/stack boundary inside one baseline TwoWords argument."""
import struct
import subprocess

from fixture import bodies, section


def exercise(root, obj, runtime, offsets):
    image = bytearray(obj.read_bytes())
    text = section(image)
    subprocess.run(["clang", "-arch", "arm64", "-c", runtime/"shim.c", runtime/"threads.c"],
                   cwd=root, check=True)
    for where, code in offsets:
        old, = struct.unpack_from("<I", text, where)
        if old >> 21 != 0xD2800000 >> 21 or not old & 0x1FFFE0:
            raise ValueError("expected nonzero MOVZ in pair initializer")
        struct.pack_into("<I", text, where, old & ~0x1FFFE0)
        (root/"bad.o").write_bytes(image)
        struct.pack_into("<I", text, where, old)
        subprocess.run(["clang", "-arch", "arm64", "bad.o", "shim.o", "threads.o",
                        "-o", "bad"], cwd=root, check=True)
        actual = subprocess.run([root/"bad"], timeout=30).returncode
        if actual != code:
            raise ValueError(("unexpected result after changing pair argument", actual, code))


def prologue(b):
    """Project the encoded fetch and STUR pairs, including X6 reuse."""
    mem, gp = "frame", "x"
    steps = []
    for i in range(8):
        read, write = b[7+2*i:9+2*i]
        if i < 6:
            if read != 0xAA0003E6 + i * 65536:
                raise ValueError(("unexpected MOV", i))
            source = f"{gp} ({read} / 65536 % 32)"
        else:
            if read != 0xF94003A6 + (i-4) * 1024:
                raise ValueError(("unexpected stack load", i))
            source = f"load 8 {mem} (fp + 16 + (unsigned-offset {read} - 16))"
        if write & ~0x1FF000 != 0xF80003A6:
            raise ValueError(("unexpected STUR", i))
        steps.append(f"    let r{i} = edit {gp} ({read} % 32) ({source}) in")
        gp = f"r{i}"
        dst = f"fp - (512 - ({write} / 4096 % 512))"
        if i == 6:
            dst = "local fp 6 + 8"  # high-field proves this normalization
        steps.append(f"    let m{i} = store 8 {mem} ({dst}) ({gp} ({write} % 32)) in")
        mem = f"m{i}"
    return "\n".join(steps) + f"\n    {mem}"


def model(b, setup):
    spill = b[20]
    return f"""
pub high-field : (fp : ℕ) → 72 ≤ fp →
    fp - (512 - {spill} / 4096 % 512) ≡ local fp 6 + 8
high-field fp room = omega

abbrev pub pair-machine : ℕ → ℕ → ℕ → (ℕ → ℕ) → (ℕ → ℕ) → Bytes → Bytes
pair-machine sp parent link args regs bytes =
    let fp = sp - 16 in
{setup}
{prologue(b)}

pub pair-projection : (sp parent link : ℕ) (args regs : ℕ → ℕ) (bytes : Bytes) →
    pair-machine sp parent link args regs bytes ≡ split-entry sp parent link args regs bytes
unfolding allocate used planned-save pack
pair-projection sp parent link args regs bytes = refl

abbrev pub split-starts : ℕ → Bool
split-starts i = eqb i 5

pub split-shape : WellPaired 8 all-words split-starts
split-shape i marked = (grind, grind, refl, refl)

pub replay-homes : (sp parent link : ℕ) (args regs : ℕ → ℕ) (bytes : Bytes) →
    let bank = allocate all-words args regs 8 in
    let frame = enter sp parent link (pack 2 sp (word-bank bank) bytes) in
    pair-machine sp parent link args regs bytes ≡ place all-words split-starts bank 8 (sp - 16) frame
unfolding used allocate pack place
replay-homes sp parent link args regs bytes = refl

pub all-pair-locals : (sp parent link : ℕ) (args regs : ℕ → ℕ) (bytes : Bytes) →
    96 ≤ sp → sp % 16 ≡ 0 → sp + 16 ≤ 2 ^ 64 →
    (i : ℕ) → i < 8 → args i < 2 ^ 64 →
    let out = pair-machine sp parent link args regs bytes in
    load 8 out (home split-starts (sp - 16) i) ≡ args i
unfolding used
all-pair-locals sp parent link args regs bytes room aligned limit i valid fits =
    let bank = allocate all-words args regs 8 in
    let stack = pack 2 sp (word-bank bank) bytes in
    let frame = enter sp parent link stack in
    let actual = placed 8 sp all-words split-starts args regs bytes frame split-shape room aligned limit
        (λ p low high. intact sp parent link stack omega p low) 8 omega i valid fits in
    rw (replay-homes sp parent link args regs bytes) actual

pub pair-locals : (sp parent link : ℕ) (args regs : ℕ → ℕ) (bytes : Bytes) →
    96 ≤ sp → sp % 16 ≡ 0 → sp + 16 ≤ 2 ^ 64 →
    args 5 < 2 ^ 64 → args 6 < 2 ^ 64 → args 7 < 2 ^ 64 →
    let fp = sp - 16 in
    let out = pair-machine sp parent link args regs bytes in
    (load 8 out (local fp 6) ≡ args 5)
    × (load 8 out (local fp 6 + 8) ≡ args 6)
    × (load 8 out (local fp 7) ≡ args 7)
pair-locals sp parent link args regs bytes room align limit small fits tail =
    rw (pair-projection sp parent link args regs bytes)
       (split-result sp parent link args regs bytes room align limit small fits tail)
"""


def read(path):
    body = bodies(path)
    main, a = body("main", 26)
    if a[25] >> 26 != 37 or not a[25] & (1 << 25):
        raise ValueError("expected backward BL")
    dest = main + 25*4 + 4*((a[25] % (1 << 26)) - (1 << 26))
    child, b = body("split", 23, dest)
    for seq in (a, b):
        if (seq[:2] != (0xA9BF7BFD, 0x910003FD) or seq[3:5] != (0xEB1B00DF, 0x5400004A)
                or seq[5] >> 26 != 5 or seq[6] != 0x910000DF):
            raise ValueError("unexpected frame")
    if a[12:14] != (0xEB3B63FF, 0x5400004A) or a[14] >> 26 != 5:
        raise ValueError("unexpected outgoing guard")
    return main, child, a[:5]+(0,)+a[6:14]+(0,)+a[15:], b[:5]+(0,)+b[6:]


def generate(main, child, a, b):
    expected = {2: 0xD10003A6 + 112*1024, 7: 0xD28000C6, 8: 0xF81D03A6,
                9: 0xD28000E6, 10: 0xF81D83A6, 11: 0xD10103FF, 20: 0xF85D03A5,
                21: 0xF85D83A6, 22: 0xF90003E6, 23: 0xD2800546, 24: 0xF90007E6}
    for i in range(5):
        expected[15+i] = 0xD2800000 + 32*(i+1) + i
    for i, word in expected.items():
        if a[i] != word:
            raise ValueError(("unexpected argument setup", i, hex(a[i]), hex(word)))
    if b[2] != 0xD10003A6 + 224*1024:
        raise ValueError("unexpected child frame depth")
    setup = []
    gp = "regs"
    for i in range(7):
        setup.append(f"    let g{i} = edit {gp} ({a[15+i]} % 32) (args {i}) in")
        gp = f"g{i}"
    setup += [
        f"    let low = store 8 bytes (sp + unsigned-offset {a[22]}) (g6 ({a[22]} % 32)) in",
        f"    let x = edit g6 ({a[23]} % 32) (args 7) in",
        f"    let stack = store 8 low (sp + unsigned-offset {a[24]}) (x ({a[24]} % 32)) in",
        "    let frame = enter sp parent link stack in",
    ]
    proof = model(b, "\n".join(setup))
    prefix = f"(movz {a[23]})"
    for i in reversed(range(5)):
        prefix = f"(cond (eqb i {i}) (movz {a[15+i]}) {prefix})"
    proof += f"""
pub split-call : ({main+25*4} + 4 * ({a[25]} % 2 ^ 26) ≡ {child} + 4 * 2 ^ 26)
    × (slot all-words 5 ≡ 8 + {a[20]} % 32)
    × (slot all-words 6 ≡ 14 + unsigned-offset {a[22]} / 8)
    × (slot all-words 7 ≡ 14 + unsigned-offset {a[24]} / 8)
unfolding used
split-call = (refl, refl, refl, refl)

pub source-pair : (parent : ℕ) (m : Bytes) → 48 ≤ parent →
    let base = parent - (512 - {a[8]} / 4096 % 512) in
    let after-low = store 8 m base (movz {a[7]}) in
    let out = store 8 after-low (parent - (512 - {a[10]} / 4096 % 512)) (movz {a[9]}) in
    (load 8 out (parent - (512 - {a[20]} / 4096 % 512)) ≡ 6)
    × (load 8 out (parent - (512 - {a[21]} / 4096 % 512)) ≡ 7)
source-pair parent m room =
    let low = store 8 m (parent - 48) 6 in
    (load_before 8 8 low (parent - 40) 7 (parent - 48) omega
        ∙ roundtrip 8 m (parent - 48) 6 omega,
     roundtrip 8 low (parent - 40) 7 omega)

pub source-to-local : (sp link : ℕ) (regs : ℕ → ℕ) (m : Bytes) →
    240 ≤ sp → sp % 16 ≡ 0 → sp + 192 ≤ 2 ^ 64 →
    let parent = sp + immediate {a[11]} + immediate {a[2]} in
    let fp = sp - 16 in
    let after-low = store 8 m (parent - 48) (movz {a[7]}) in
    let bytes = store 8 after-low (parent - 40) (movz {a[9]}) in
    let args = λ (i : ℕ). cond (eqb i 5) (load 8 bytes (parent - 48))
                  (cond (eqb i 6) (load 8 bytes (parent - 40)) {prefix}) in
    let out = pair-machine sp parent link args regs bytes in
    (load 8 out (local fp 6) ≡ 6)
    × (load 8 out (local fp 6 + 8) ≡ 7)
    × (load 8 out (local fp 7) ≡ 42)
source-to-local sp link regs m room align limit =
    let parent = sp + immediate {a[11]} + immediate {a[2]} in
    let bytes = store 8 (store 8 m (parent - 48) (movz {a[7]})) (parent - 40) (movz {a[9]}) in
    let args = λ (i : ℕ). cond (eqb i 5) (load 8 bytes (parent - 48))
                  (cond (eqb i 6) (load 8 bytes (parent - 40)) {prefix}) in
    let values = source-pair parent m omega in
    let got = pair-locals sp parent link args regs bytes omega align omega
        (omega (values.0)) (omega (values.1)) omega in
    (got.0 ∙ values.0, got.1 ∙ values.1, got.2)
"""
    bad = [
        ("split-starts i = eqb i 5", "split-starts i = eqb i 5 || eqb i 6", "split-shape"),
        ("split-starts i = eqb i 5", "split-starts i = eqb i 7", "split-shape"),
        ("split-starts i = eqb i 5", "split-starts i = eqb i 4", "replay-homes"),
        ("(local fp i + 8) (local fp i)", "(local fp i + 4) (local fp i)", "address-order"),
        ("(home starts fp t) (planned-read fp bank prev (slot kinds t))",
         "(home starts fp t) (planned-read fp bank prev (slot kinds 0))", "placed"),
        ("(load 8 out (local fp 7) ≡ 42)", "(load 8 out (local fp 7) ≡ 43)", "source-to-local"),
        ("slot kinds (suc i) ≡ 9 + words", "slot kinds (suc i) ≡ 8 + words", "two-words"),
        ("(base + 8) hi\n\npub pair-read", "base hi\n\npub pair-read", "pair-read"),
        (f"512 - {b[20]} / 4096", f"512 - {b[20]+4096} / 4096", "high-field"),
        (f"edit g4 ({a[20]} % 32)", f"edit g4 ({a[20]-1} % 32)", "pair-projection"),
        (f"slot all-words 6 ≡ 14 + unsigned-offset {a[22]}", f"slot all-words 6 ≡ 14 + unsigned-offset {a[24]}", "split-call"),
        (f"512 - {a[21]} / 4096", f"512 - {a[21]-32768} / 4096", "source-pair"),
    ]
    return proof, bad


def evidence(root, obj, runtime):
    words = read(obj)
    if words != read(root/"app"):
        raise ValueError("pair projection differs after linking")
    main = words[0]
    result = generate(*words)
    exercise(root, obj, runtime, [(main+7*4, 81), (main+9*4, 82)])
    print("Checked pair.rt object, executable and exit codes 42, 81 and 82")
    return result
