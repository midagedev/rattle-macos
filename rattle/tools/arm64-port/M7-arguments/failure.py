# SPDX-License-Identifier: Apache-2.0
"""Exercise the first mismatch at each test without modifying the input file."""
import struct
import subprocess
from fixture import section


def routes(words, mixed):
    _, _, a, b = words
    labels = ([11+2*i for i in range(8)] + list(range(27, 33)) + [35] if mixed
              else list(range(11, 17)) + [17, 19])
    codes = [80]*8 + [81]*6 + [82] if mixed else [80]*6 + [81]*2
    branches = [i for i, w in enumerate(b) if w in (0x54000060, 0x540000C0)]
    if len(branches) != len(labels):
        raise ValueError("unexpected number of equality tests")
    for i, (site, mov, code) in enumerate(zip(branches, labels, codes)):
        if b[site-1] != 0xF10000DF or b[site+1] != 0xD503201F:
            raise ValueError("review equality fallthrough")
        pc = site+2
        jumps = []
        while pc < len(b) and b[pc] >> 26 == 5:
            displacement = b[pc] % (1 << 26)
            if not 0 < displacement < 1 << 25:
                raise ValueError("expected forward error jump")
            jumps.append(b[pc])
            pc += displacement
        if b[pc:pc+4] != (0xD2800006 + 32*code, 0x910003BF, 0xA8C17BFD, 0xD65F03C0):
            raise ValueError(("unexpected error return", i, pc))
        if a[mov] >> 23 != 0xD2800000 >> 23 or not a[mov] & 0x1FFFE0:
            raise ValueError("expected nonzero MOVZ")
        yield i, site, mov, code, jumps, pc


def exercise(root, obj, words, mixed, runtime):
    main, _, a, _ = words
    image = bytearray(obj.read_bytes())
    text = section(image)
    subprocess.run(["clang", "-arch", "arm64", "-c", runtime/"shim.c", runtime/"threads.c"],
                   cwd=root, check=True)
    for i, _, mov, code, _, _ in routes(words, mixed):
        offset = main + 4*mov
        struct.pack_into("<I", text, offset, a[mov] & ~0x1FFFE0)
        (root/"bad.o").write_bytes(image)
        struct.pack_into("<I", text, offset, a[mov])
        subprocess.run(["clang", "-arch", "arm64", "bad.o", "shim.o", "threads.o",
                        "-o", f"error-{i}"], cwd=root, check=True)
        actual = subprocess.run([root/f"error-{i}"], timeout=30).returncode
        if actual != code:
            raise ValueError(("wrong short-circuit result", i, code, actual))
    print(f"Checked {i+1} independent native argument failures")


def evidence(words, mixed):
    _, _, a, b = words
    claims = ""
    bad = []
    for i, site, mov, code, jumps, pc in routes(words, mixed):
        changed = a[mov] & ~0x1FFFE0
        condition = f"different (literal {changed}) {i+1}" if not mixed else (
            f"compare-at {i} (literal {changed}) (expected {i})")
        end = f"{site} + 2" + "".join(f" + ({w} % 2 ^ 26)" for w in jumps)
        label = f"failure-{i}"
        claims += f"""
pub {label} : ({condition} ≡ 1)
    × ({end} ≡ {pc}) × (literal {b[pc]} ≡ {code})
    × ({b[pc+2]} / 32768 % 128 * 8 ≡ 16)
    × ({b[pc+3]} + 0 ≡ 0xD65F03C0)
{label} = (refl, refl, refl, refl, refl)
"""
        if mixed:
            ran = f"body {i+1} fp expected m"
            slot = f"spill-test fp {i}"
            unit = f"mixed-fail {i} fp value expected m"
            protect = f"untouched {i+1} fp expected m"
            depth = 336
            arg = 15 if i == 14 else i
            prefix = f"Passed {i} fp expected m"
            before = "load 8 m (local fp (index-of j)) ≡ inputs (index-of j)"
            prefix_proof = f"mixed-prefix {i} fp inputs expected m omega omega agreed{'.0'*(15-i)} earlier"
        else:
            ran = f"comparisons {i+1} fp m"
            slot = f"scratch fp {i}"
            unit = f"integer-fail {i} fp value m"
            protect = f"protected {i+1} fp m"
            depth = 224
            arg = i
            prefix = f"Taken {i} fp m"
            before = "load 8 m (local fp j) ≡ suc j"
            prefix_proof = f"integer-prefix {i} fp m omega omega earlier"
        claims += f"""
pub early-{i} : (fp parent value : ℕ) (m : Bytes) → {depth} ≤ fp → fp + 48 ≤ parent →
    ((j : ℕ) → j < {i} → {before}) →
    load 8 m (local fp {arg}) ≡ value → {condition.replace(f"(literal {changed})", "value")} ≡ 1 →
    {prefix} ×
    (load 8 ({ran}) ({slot}) ≡ 1)
    × Returns fp parent {code} m ({ran})
early-{i} fp parent value m room space earlier loaded mismatch =
    ({prefix_proof}, {unit} omega omega loaded mismatch,
     error-exit fp parent (literal {b[pc]}) m ({ran}) space omega
        (λ p high. {protect} omega omega p omega))
"""
        if i == 0:
            bad.append((f"({end} ≡ {pc})", f"({end} ≡ {pc+1})", label))
    return claims, bad


def from_caller(words, mixed):
    main, _, a, _ = words
    if mixed:
        count, tail, depth, pc = 16, 2, 352, main+38*4
        args, entry, theorem = "inputs", "mixed-entry", "entry-values"
        claims = """
pub inputs-fit : (i : ℕ) → inputs i < 2 ^ 64
inputs-fit i = grind
"""
    else:
        count, tail, depth, pc = 9, 3, 240, main+24*4
        args, entry, theorem = "parameters", "word-entry", "word-values"
        claims = ""
    bad = []
    for i, _, mov, code, _, _ in routes(words, mixed):
        changed = a[mov] & ~0x1FFFE0
        arg = 15 if mixed and i == 14 else i
        if mixed:
            prefix = f"Passed {i} fp expected m"
            tests = f"body {i+1} fp expected m"
            pred = f"spill-test fp {i}"
            earlier = "keep.1 (index-of j) grind grind (inputs-fit (index-of j))"
            dst = 6 if arg < 8 or arg >= 14 else arg-8
        else:
            prefix = f"Taken {i} fp m"
            tests = f"comparisons {i+1} fp m"
            pred = f"scratch fp {i}"
            earlier = "keep.1 j omega (inl small) (omega (literals j omega)) ∙ literals j omega"
            dst = min(arg, 6)
        mismatch = (f"compare-at {i} value (expected {i})" if mixed
                    else f"different value {i+1}")
        claims += f"""
pub patched-{i} : (movz {a[mov]} ≡ {args} {arg})
    × ({changed} / 2 ^ 21 ≡ {a[mov]} / 2 ^ 21)
    × ({changed} % 32 ≡ {dst}) × (movz {changed} ≡ 0)
patched-{i} = (refl, refl, refl, refl)

pub replacement-{i} : (sp base value : ℕ) (initial : Bytes) →
    value < 2 ^ 64 → {mismatch} ≡ 1 →
    {depth} ≤ sp → sp % 16 ≡ 0 → outgoing sp {tail} ≤ 2 ^ 64 →
    let parent = sp + immediate {a[7]} + immediate {a[2]} in
    let fp = sp - 16 in
    let m = {entry} sp parent (base + {pc}) (edit {args} {arg} value) initial in
    {prefix} × (load 8 ({tests}) ({pred}) ≡ 1)
    × Returns fp parent {code} m ({tests})
replacement-{i} sp base value initial fits mismatch room align limit =
    let parent = sp + immediate {a[7]} + immediate {a[2]} in
    let fp = sp - 16 in
    let args = edit {args} {arg} value in
    let m = {entry} sp parent (base + {pc}) args initial in
    let copies = {theorem} sp parent (base + {pc}) args initial room align limit in
    let keep = changed-slot {count} fp {args} {arg} value m omega fits copies in
    early-{i} fp parent value m omega omega (λ j small. {earlier}) keep.0 mismatch

pub from-caller-{i} : (sp base : ℕ) (x d : ℕ → ℕ) (initial : Bytes) →
    {depth} ≤ sp → sp % 16 ≡ 0 → outgoing sp {tail} ≤ 2 ^ 64 →
    let parent = sp + immediate {a[7]} + immediate {a[2]} in
    let fp = sp - 16 in
    let m = physical sp parent (base + {pc}) (edit {args} {arg} (movz {changed})) x d initial in
    {prefix} × (load 8 ({tests}) ({pred}) ≡ 1)
    × Returns fp parent {code} m ({tests})
from-caller-{i} sp base x d initial room align limit =
    let parent = sp + immediate {a[7]} + immediate {a[2]} in
    let same = physical-entry sp parent (base + {pc}) (edit {args} {arg} (movz {changed})) x d initial in
    rw same (replacement-{i} sp base (movz {changed}) initial omega failure-{i}.0 room align limit)
"""
        if i == 0:
            bad.append((f"movz {a[mov]} ≡ {args} 0", f"movz {a[mov]} ≡ {args} 1", "patched-0"))
    return claims, bad
