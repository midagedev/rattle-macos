# SPDX-License-Identifier: Apache-2.0
"""Check the fixed caller inventory and generate a theorem at each absorption BL."""
from collections import Counter
import re
import struct
import subprocess

LEAVES = ("keep_and64", "keep_or64", "keep_and32", "keep_or32")
CONTROLS = ("return64", "return32", "other", "changed")


def text(data):
    pos = 32
    for _ in range(struct.unpack_from("<I", data, 16)[0]):
        cmd, size = struct.unpack_from("<II", data, pos)
        if cmd == 0x19:
            for j in range(struct.unpack_from("<I", data, pos+64)[0]):
                fields = struct.unpack_from("<16s16sQQ6I", data, pos+72+80*j)
                label, seg, addr, length, off, _, rel, count, *_ = fields
                if (label.rstrip(b"\0"), seg.rstrip(b"\0")) == (b"__text", b"__TEXT"):
                    if length % 4 or off+length > len(data):
                        raise ValueError("bad text size")
                    edits = [struct.unpack_from("<i", data, rel+8*i)[0] for i in range(count)]
                    return addr, data[off:off+length], edits
        pos += size
    raise ValueError("no caller text")


def scan(data, symbols):
    return inventory(*text(data), symbols)


def inventory(base, code, edits, symbols):
    names = [(int(a, 16), name) for a, name in
             re.findall(r"^([0-9a-fA-F]+) [Tt] (.+)$", symbols, re.M)]
    targets = {}
    for name in ("main", *LEAVES, *CONTROLS):
        label = "app::" + name
        pc, = [addr for addr, sym in names if sym == label]
        if sorted(sym for addr, sym in names if addr == pc) != [label, label+".thunk"]:
            raise ValueError("unexpected symbol alias at " + label)
        targets[name] = pc - base
    end = targets[LEAVES[0]]
    if targets["main"] or not 0 < end < len(code) or any(0 <= i < end for i in edits):
        raise ValueError("expected fixed main without text relocations")
    if any(0 < addr-base < end for addr, _ in names):
        raise ValueError("unexpected symbol inside main")
    entries = {v: k for k, v in targets.items() if k != "main"}
    calls = {}
    for i, (word,) in enumerate(struct.iter_unpack("<I", code)):
        pc = 4*i
        if pc < end and word & 0xfffffc1f == 0xd63f0000:
            raise ValueError("BLR in main")
        if word >> 26 != 37:
            continue
        dst = pc + 4 * (((word & 0x3ffffff) ^ 0x2000000) - 0x2000000)
        if pc >= end:
            if dst in entries and entries[dst] in LEAVES:
                raise ValueError("additional direct caller")
            continue
        if dst not in entries or pc+8 > end:
            raise ValueError("unknown BL in main")
        calls[pc] = (entries[dst], word, struct.unpack_from("<I", code, pc+4)[0])
    if Counter(v[0] for v in calls.values()) != Counter({k: 16 for k in entries.values()}):
        raise ValueError(("unexpected BL multiplicity", Counter(v[0] for v in calls.values()), entries))
    return base, targets, calls


def caller_words(obj, data, symbols, delta, expected):
    original = obj.read_bytes()
    names = subprocess.check_output(["nm", "-n", obj], text=True)
    base, entries, calls = scan(original, names)
    loaded, final, linked = scan(data, symbols)
    if base or loaded != delta or entries != final or calls != linked:
        raise ValueError("object and linked call inventories differ")
    original_code = text(original)[1]
    selected = {}
    for pc, (name, bl, next_word) in calls.items():
        if name in LEAVES:
            d = 24 + 16 * len(selected)
            n = (2 if d <= 256 else 4) + int(name.endswith("32"))
            spill = struct.unpack_from(f"<{n}I", original_code, pc+4)
            selected[pc+loaded] = (name, bl, next_word, d, spill)
            expected[pc+loaded] = bl
            expected.update((pc+loaded+4+4*k, w) for k, w in enumerate(spill))
    if len(expected) != 375:
        raise ValueError("unexpected overlapping calls or continuations")
    _, code, edits = text(data)
    first = min(calls)
    bad = bytearray(code)
    struct.pack_into("<I", bad, 0, 0x94000000 | (entries[LEAVES[0]] >> 2))
    for case in ((bad, edits, symbols),
                 (code, [*edits, first], symbols),
                 (code, edits, symbols + f"\n{loaded+entries[LEAVES[0]]:016x} t alias\n"),
                 (struct.pack("<I", 0xd63f0000) + code[4:], edits, symbols)):
        try:
            inventory(loaded, *case)
        except ValueError:
            continue
        raise ValueError("caller mutation accepted")
    print(f"Caller census: {entries[LEAVES[0]]//4} words, {len(calls)} BL, four rejected inventory mutations")
    prologue = struct.unpack_from("<7I", original_code)
    expected.update((loaded+4*k, w) for k,w in enumerate(prologue))
    return selected, census(loaded, code, entries, calls), code



def generate(code, calls, indices, start, handler, rule, width, actual, label, mutations):
    # loaded-*.16 supplies Complete after two placement and 14 RX facts.
    inner = "and" if rule == "or" else "or"
    seen = 0
    for pc, (name, word, following, d, spill) in calls.items():
        if name != f"keep_{rule}{width}":
            continue
        i, j = indices[pc], indices[pc+4]
        ident = f"call-{rule}{width}-{seen}"
        seen += 1
        args = f"u{width} {width} bit_{rule} bit_{inner} {start} {handler}"
        moves = " ".join(f"(read-image z ({start+off} + z))" for off in (28, 36, 48))
        stmt = f"""(z : ℕ) → text-end + z ≤ 2 ^ 64 → z % 4 ≡ 0 →
    (fetch z {pc} ≡ some {word})
    × (fetch z {pc+4} ≡ some {following})
    × ({pc} + z + 4 ≡ {pc+4} + z)
    × RoundTrip {args} {moves} z {pc} (read-image z ({pc} + z))"""
        yield f"""
pub {ident} : {stmt}
{ident} z fits aligned =
    (rx-{i} z fits aligned, rx-{j} z fits aligned, omega,
     invoke {actual} z {pc} (read-image z ({pc} + z))
        ({label} z fits aligned).16 omega (λ regs.
            let dst : target26 ({pc} + z) {word} ≡ {start} + z = omega in
            let lr : ({pc} + z + 4) % 2 ^ 64 ≡ {pc} + z + 4 = omega in
            rw (fetch-{i} z fits, dst, lr) refl))
"""
        yield continuation(ident, width, start, handler, args, moves, pc, indices, d, spill, mutations)
        pcs = list(calls)
        k = pcs.index(pc)
        if k+1 < len(pcs):
            nxt = pcs[k+1]
            ws = steps(code, min(indices), pc+4, nxt)
            pair = " ".join(f"(read-image z ({start+off} + z))" for off in (28,36))
            yield f"""
pub forward-{ident} : (z : ℕ) → text-end + z ≤ 2 ^ 64 → z % 4 ≡ 0 →
    Progress {start} {handler} {pair} z {pc} {nxt}
forward-{ident} z fits aligned =
    proceed {args} {moves} z {pc} (read-image z ({pc} + z)) {nxt} {ws}
        ({ident} z fits aligned).3 refl
"""
        if seen == 1:
            for key, before, after in (
                ("wrong-target", args, args.replace(str(start), str(start+4))),
                ("wrong-link", f"{pc+4} + z", f"{pc+8} + z"),
                ("wrong-bl", f"read-image z ({pc} + z)", f"read-image z ({pc+4} + z)"),
                ("wrong-cont", f"some {following}", f"some {following^1}"),
            ):
                bad = f"{key}-{rule}{width}"
                mutations[bad] = f"pub {bad} : {stmt.replace(before, after, 1)}\n{bad} = {ident}\n"

def census(base, code, entries, calls):
    # Tag each BL target with +2. Keep 0 for non-calls and 1 for BLR.
    source = """
abbrev pub call-destination : ℕ → ℕ → ℕ
call-destination pc w = cond (eqb (w / 67108864) 37) (target26 pc w + 2)
    (cond (eqb (mask w 0xfffffc1f) 0xd63f0000) 1 0)
"""
    end = entries[LEAVES[0]]
    checks = []
    for pc in range(0, end, 4):
        word, = struct.unpack_from("<I", code, pc)
        dst = base + entries[calls[pc][0]] + 2 if pc in calls else 0
        checks.append(f"(call-destination {base+pc} {word} ≡ {dst})")
    for offset in range(0, len(checks), 48):
        chunk = checks[offset:offset+48]
        source += f"\npub census-{offset} : " + "\n    × ".join(chunk)
        source += f"\ncensus-{offset} = (" + ", ".join(["refl"]*len(chunk)) + ")\n"
    return source

def continuation(ident, width, start, handler, args, moves, pc, indices, d, spill, mutations):
    fields = list(spill)
    if width == 64:
        fields.insert(0, 0)
    if d <= 256:
        fields = [fields[0], 0, fields[1], 0, fields[2]]
    code = " ".join(map(str, fields))
    claims = " × ".join(f"(fetch z {pc+4+4*i} ≡ some {w})" for i,w in enumerate(spill))
    reads = ", ".join(f"rx-{indices[pc+4+4*i]} z fits aligned" for i in range(len(spill)))
    pair = " ".join(f"(read-image z ({start+off} + z))" for off in (28,36))
    if d in (24, 264, 536):
        for i, word in enumerate(fields):
            if word:
                bad = f"bad-spill-{d}-{i}"
                altered = fields.copy()
                altered[i] ^= 1
                mutations[bad] = f"""
pub {bad} : SpillCode {width} {d} {" ".join(map(str, altered))}
unfolding encode transfer_fields offset_bits
{bad} = (refl, refl, refl, refl, refl)
"""
    return f"""
pub spill-{ident} : (z : ℕ) → text-end + z ≤ 2 ^ 64 → z % 4 ≡ 0 →
    (c : Context) (g : Generics) (rest : List Ty) →
    {claims} × Continued {width} {start} {handler} {pair} z {pc} {d} {code}
unfolding encode transfer_fields offset_bits
spill-{ident} z fits aligned c g rest =
    ({reads}, continue-at {args} {moves} z {pc} (read-image z ({pc} + z)) {d} {code}
        ({ident} z fits aligned).3 (λ h. grind) omega omega refl
        (refl, refl, refl, refl, refl) c g rest)
"""


def steps(code, base, pc, end):
    words = []
    while pc < end:
        word, = struct.unpack_from("<I", code, pc-base)
        words.append(str(word))
        if word == 0x540000c0:
            nop, mov, reset, pair, ret = struct.unpack_from("<5I", code, pc-base+4)
            if (nop, mov & 0xffe0001f, reset, pair, ret) != (
                    0xd503201f, 0xd2800006, 0x910003bf, 0xa8c17bfd, 0xd65f03c0):
                raise ValueError("unexpected failure exit")
            pc += 24
        else:
            pc += 4
    if pc != end:
        raise ValueError("path skipped the next BL")
    return "(" + " ∷ ".join([*words, "[]"]) + ")"


def prologue(code, indices, calls, expected, trap, mutations):
    base = min(indices)
    dst = min(calls)
    ws = steps(code, base, base+28, dst)
    instr = (0xa9bf7bfd, 0x910003fd, 0xd12043a6, 0xeb1b00df, 0x5400004a,
             0x14000000 + (trap-base-20)//4, 0x910000df)
    claims = " × ".join(f"(fetch z {base+4*k} ≡ some {w})" for k,w in enumerate(instr))
    reads = ", ".join(f"rx-{indices[base+4*k]} z fits aligned" for k in range(7))
    mutations.update({
        "write-x29": "pub write-x29 : walk 4 (0xd280001d ∷ []) ≡ 8\nwrite-x29 = refl\n",
        "write-sp": "pub write-sp : walk 4 (0x910003bf ∷ []) ≡ 8\nwrite-sp = refl\n",
        "wrong-skip": "pub wrong-skip : walk 4 (0x540000a0 ∷ []) ≡ 28\nwrong-skip = refl\n",
        "wrong-stack": f"pub wrong-stack : (z : ℕ) → text-end + z ≤ 2 ^ 64 → z % 4 ≡ 0 → fetch z {base+8} ≡ some 0xd12003a6\nwrong-stack = rx-{indices[base+8]}\n",
    })
    return f"""
pub main-frame : (z : ℕ) → text-end + z ≤ 2 ^ 64 → z % 4 ≡ 0 →
    {claims}
    × ((top limit : ℕ) (regs : Regs) → 16 ≤ top → top < 2 ^ 63 → limit < 2 ^ 63 →
       cmp-test (stack top) limit 10 ≡ true →
       let site = control regs ({base+16} + z) in
       (test-step site (cmp-test (stack top) limit) 0x5400004a ≡ some (at site ({base+24} + z) site.lr))
       × FrameAt {dst} (stack top) (top - 16))
main-frame z fits aligned =
    ({reads}, λ top limit regs low high bound taken.
        let dst : dest19 ({base+16} + z) 0x5400004a ≡ {base+24} + z = omega in
        (rw (taken, dst) refl,
         begin {{base = {base}}} {{limit = limit}} {{ws = {ws}}} low high bound taken refl))
"""
