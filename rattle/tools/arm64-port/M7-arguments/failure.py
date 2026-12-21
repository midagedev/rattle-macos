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
            unit = f"mixed-fail {i} fp expected m"
            protect = f"untouched {i+1} fp expected m"
            depth = 336
            arg = 15 if i == 14 else i
            prefix = f"Passed {i} fp expected m"
            before = "load 8 m (local fp (index-of j)) ≡ inputs (index-of j)"
            prefix_proof = f"mixed-prefix {i} fp inputs expected m omega omega agreed{'.0'*(15-i)} earlier"
        else:
            ran = f"comparisons {i+1} fp m"
            slot = f"scratch fp {i}"
            unit = f"integer-fail {i} fp m"
            protect = f"protected {i+1} fp m"
            depth = 224
            arg = i
            prefix = f"Taken {i} fp m"
            before = "load 8 m (local fp j) ≡ suc j"
            prefix_proof = f"integer-prefix {i} fp m omega omega earlier"
        claims += f"""
pub early-{i} : (fp parent : ℕ) (m : Bytes) → {depth} ≤ fp → fp + 48 ≤ parent →
    ((j : ℕ) → j < {i} → {before}) →
    load 8 m (local fp {arg}) ≡ literal {changed} →
    {prefix} ×
    (load 8 ({ran}) ({slot}) ≡ 1)
    × Returns fp parent {code} m ({ran})
early-{i} fp parent m room space earlier zeroed =
    ({prefix_proof}, {unit} omega omega zeroed {label}.0,
     error-exit fp parent (literal {b[pc]}) m ({ran}) space omega
        (λ p high. {protect} omega omega p omega))
"""
        if i == 0:
            bad.append((f"({end} ≡ {pc})", f"({end} ≡ {pc+1})", label))
    return claims, bad
