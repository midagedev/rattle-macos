# SPDX-License-Identifier: Apache-2.0
"""Specialize object proofs to signed __TEXT bytes and their new PCs."""
from pathlib import Path
import re
import subprocess
import sys

LAYOUT = Path(__file__).resolve().parent.parent / "M7-layout"


def balanced_image(source, data, count):
    # Keep sparse file-byte lookup shallow for hundreds of independently
    # reduced fetches. Validate each leaf against the original signed file.
    row, = [line for line in source.splitlines() if line.startswith("image pos = ")]
    leaves = [(int(k), int(v)) for k, v in re.findall(r"cond \(eqb pos (\d+)\) (\d+)", row)]
    if len(leaves) != count*4 or [k for k, _ in leaves] != sorted(set(k for k, _ in leaves)):
        raise ValueError("malformed image projection")
    if any(data[k] != v for k, v in leaves):
        raise ValueError("image projection mismatch")

    def tree(items):
        if len(items) == 1:
            k, v = items[0]
            return f"cond (eqb pos {k}) {v} 0"
        i = len(items)//2
        return f"cond (ltb pos {items[i][0]}) ({tree(items[:i])}) ({tree(items[i:])})"

    return source.replace(row, "image pos = " + tree(leaves))


def linked(exe, cases, obj):
    from callers import caller_words, generate, prologue
    sys.path.insert(0, str(LAYOUT))
    from macho_facts import facts
    subprocess.run(["codesign", "-v", exe], check=True)
    names = subprocess.check_output(["nm", "-n", exe], text=True)

    def address(name):
        s, = re.findall(rf"^([0-9a-fA-F]+) [Tt] {re.escape(name)}$", names, re.M)
        return int(s, 16)

    trap = address("_overflow")
    delta = trap - cases[0][3][1]
    if delta < 0:
        raise ValueError("unsupported negative placement")
    expected = {}
    sites = []
    for rule, width, words, prefix in cases:
        symbol = f"app::keep_{rule}{width}"
        start = address(symbol)
        if start != address(symbol + ".thunk"):
            raise ValueError("expected entry and thunk aliases")
        sites.append((start, rule, width, words, prefix))
        expected.update((start + i*4, word)
                        for i, word in enumerate((*prefix[2:-1], *words)))
        expected[trap] = prefix[-1]
    if len(expected) != 53:
        raise ValueError("overlapping adapter instructions")
    data = exe.read_bytes()
    calls, census, code = caller_words(obj, data, names, delta, expected)
    indices = {pc: i for i, pc in enumerate(sorted(expected))}

    def rx(index, fields, permission):
        file, size, vm, *_ = fields
        maximum, initial = permission
        args = " ".join(map(str, fields))
        yield f"""
abbrev pub fetch : ℕ → ℕ → Option ℕ
fetch z p = checked-word image {file} {size} {vm} {initial} {maximum} z (p + z)
"""
        for pc, i in indices.items():
            yield f"""
pub rx-{i} : (z : ℕ) → text-end + z ≤ 2 ^ 64 → z % 4 ≡ 0 →
    fetch z {pc} ≡ some {expected[pc]}
rx-{i} z fits aligned =
    checked-fetch image {args} {pc} {expected[pc]} {initial} {maximum} mapped-{index}
        refl refl omega omega refl z fits aligned (fetch-{i} z fits)
"""

    loaded = "\n".join(("from std.Option use Option, some, none",
                        "from Prim.Native.Nat use ◌%◌", "from native.Bool use ltb",
                        "from std.Bool use true, false",
                        (LAYOUT/"Lib.antt").read_text(), (LAYOUT/"Segment.antt").read_text(),
                        facts(data, expected, None, emit_rx=rx)))
    loaded = balanced_image(loaded, data, len(expected))
    imports = "pub mod Loaded\nfrom A64Absorb.Loaded use text-end, fetch, read-image, "
    imports += ", ".join(f"rx-{i}, fetch-{i}" for i in indices.values()) + "\n"
    imports += "from A64Steps use target26\n"
    imports += "from Prim.Native.Nat use ◌/◌, bit_and as mask\n"
    imports += "from RattleMiniA64.A64.Encoding use encode, transfer_fields, offset_bits\n"
    extra = census
    mutations = {
        "hidden-bl": "pub hidden-bl : call-destination 4096 0x94000001 ≡ 0\nhidden-bl = refl\n",
        "hidden-blr": "pub hidden-blr : call-destination 4096 0xd63f0200 ≡ 0\nhidden-blr = refl\n",
    }
    extra += prologue(code, indices, calls, expected, trap, mutations)
    for start, rule, width, words, prefix in sites:
        entry, handler = prefix[:2]
        pcs = [start + i*4 for i in range(13)] + [trap]
        inner = "and" if rule == "or" else "or"
        args = f"u{width} {width} bit_{rule} bit_{inner} "
        args += " ".join(map(str, (start, trap, *prefix[2:], *words)))
        # Complete takes the trap after the prefix, before the six tail words.
        order = pcs[:7] + [trap] + pcs[7:-1]
        actual = f"u{width} {width} bit_{rule} bit_{inner} {start} {trap} "
        actual += " ".join(f"(read-image z ({pc} + z))" for pc in order)
        inputs = " ".join(f"(read-image z ({pc} + z))" for pc in order)
        reads = " ".join(f"(fetch-{indices[pc]} z fits)" for pc in order)
        label = f"loaded-{rule}{width}"
        claims = "\n    × ".join(f"(fetch z {pc} ≡ some {expected[pc]})" for pc in pcs)
        proofs = ",\n     ".join(f"rx-{indices[pc]} z fits aligned" for pc in pcs)
        statement = f"""(z : ℕ) → text-end + z ≤ 2 ^ 64 → z % 4 ≡ 0 →
    ({entry} + {delta} + z ≡ {start} + z)
    × ({handler} + {delta} + z ≡ {trap} + z)
    × {claims}
    × Complete {actual}
    × ((sp limit : ℕ) → sp % 16 ≡ 0 → 16 ≤ sp → sp < 2 ^ 63 → limit < 2 ^ 63 →
       SafeStart {start} {trap} z sp limit)"""
        extra += f"""
pub {label} : {statement}
{label} z fits aligned =
    (omega, omega, {proofs},
     substitute {args} {inputs} {reads} (guarded {args} (refl, refl, refl, refl, refl, refl, refl, refl, refl) cpu-{rule}{width}),
     λ sp limit even low high bound. (omega, omega, omega, even, low, high, bound))
"""
        for what, before, after in (
            ("base", f"{entry} + {delta}", f"{entry} + {delta+4}"),
            ("branch", f"fetch z {start+20}", f"fetch z {start+16}"),
            ("trap", f"fetch z {trap}", f"fetch z {trap+4}"),
            ("slide", f"read-image z ({start+20} + z)", f"read-image z ({start+20} + 4 + z)"),
            ("ret", f"some {words[-1]}", f"some {words[-1]^32}"),
        ):
            name = f"bad-{what}-{rule}{width}"
            altered = statement.replace(before, after, 1)
            if altered == statement:
                raise ValueError(name)
            mutations[name] = f"pub {name} : {altered}\n{name} = {label}\n"
        extra += "".join(generate(code, calls, indices, start, trap, rule, width, actual, label, mutations))
    return imports, loaded, extra, mutations
