# SPDX-License-Identifier: Apache-2.0
"""Instantiate the unary transfer lemma on the two baseline thunks."""


def proof(phases, templates):
    # All non-spill instructions are matched verbatim in the extractor.
    callee = templates["mylib::next.thunk"][0]
    caller = templates["app::main.thunk"][0]
    move, narrow, add, mask = callee[7], callee[8], callee[11], caller[9]
    if (move, narrow, add, mask) != (0xaa0003e6, 0xd3401cc6, 0xb10004c6, 0xd3401cc6):
        raise ValueError("review unary instruction order")
    steps = []

    def unary(word, shift=5):
        steps.append((str((word >> shift) & 31), str(word & 31)))

    def spill(number, frame):
        _, st, ld = phases[number]
        steps.extend([(f"({st} % 32)", f"(tag {frame} {st})"),
                      (f"(tag {frame} {ld})", f"({ld} % 32)")])

    unary(move, 16)
    unary(narrow)
    depth = f"(frame {phases[2][0]})"
    spill(0, depth)
    unary(add)
    spill(1, depth)
    unary(mask)
    spill(2, 0)

    # X6 is the observed result. The incoming argument is in X0.
    count = len(steps)
    text = f"""
abbrev pub live-{count} : Map
live-{count} k = cond (eqb k 6) 1 0
"""
    for i in reversed(range(count)):
        src, dst = steps[i]
        text += f"""
abbrev pub live-{i} : Map
live-{i} = live_in live-{i+1} {src} {dst}
"""
    # Include the exact positions where a dead X6 may be overwritten.
    # Immediately after a store its value is recovered from the slot.
    live = ["0", "6", "6", f"(tag {depth} {phases[0][1]})", "6", "6",
            f"(tag {depth} {phases[1][1]})", "6", "6",
            f"(tag 0 {phases[2][1]})", "6"]
    for i, k in enumerate(live):
        text += f"""
pub needed-{i} : live-{i} {k} ≡ 1
needed-{i} = refl
"""
    for i in (3, 6, 9):
        text += f"""
pub scratch-{i} : (state : Map) (x : ℕ) →
    agree live-{i} state (λ k. cond (eqb k 6) x (state k))
scratch-{i} state x = dead_write live-{i} state 6 x refl
"""

    text += "\nabbrev pub run : Map → (ℕ → Map) → Map\nrun state ops =\n"
    state = "state"
    chain = "same"
    for i, (src, dst) in enumerate(steps):
        text += f"    let s{i} = transfer {state} {src} {dst} (ops {i}) in\n"
        state = f"s{i}"
        chain = f"(step live-{i+1} _ _ {src} {dst} (ops {i}) {chain})"
    text += f"""    {state}

pub incoming : (a b : Map) → a 0 ≡ b 0 → agree live-0 a b
incoming a b argument k needed = grind

pub flow : (a b : Map) (ops : ℕ → Map) → a 0 ≡ b 0 →
    run a ops 6 ≡ run b ops 6
flow a b ops argument = let same = incoming a b argument in {chain} 6 refl
"""
    return text


def nested(phases):
    sub, st, ld = phases[0]
    _, second, read = phases[1]
    outer, out, back = phases[2]
    depth = f"(frame {outer})"
    text = ""
    for i, (adjust, store, load) in enumerate(phases):
        d = depth if i < 2 else "0"
        text += f"""
pub physical-{i} : (sp : ℕ) → sp % 16 ≡ 0 → {depth} + frame {sub} ≤ sp →
    Physical sp {d} {adjust} {store} × Physical sp {d} {adjust} {load}
    × (tag {d} {store} ≡ tag {d} {load})
physical-{i} sp aligned room =
    physical sp {d} {adjust} {store} {load} phase-{i}.0 omega aligned refl
"""
    return text + f"""
pub nested : (m : Bytes) (sp x y z : ℕ) → sp % 16 ≡ 0 →
    {depth} + frame {sub} ≤ sp → sp < 2 ^ 64 →
    x < 256 ^ 8 → y < 256 ^ 8 → z < 256 ^ 8 →
    let inner = sp - {depth} in
    let during = written (written m inner {st} x) inner {second} y in
    let final = written during sp {out} z in
    (inner % 16 ≡ 0) × (inner - frame {sub} + frame {sub} ≡ inner)
    × ((k : ℕ) → inner ≤ k → during k ≡ m k)
    × (load 8 final (at_word inner {ld}) ≡ x)
    × (load 8 final (at_word inner {read}) ≡ y)
    × (load 8 final (at_word sp {back}) ≡ z)
    × (load 8 final (sp - 16) ≡ load 8 m (sp - 16))
    × (load 8 final (sp - 8) ≡ load 8 m (sp - 8))
nested m sp x y z aligned room fits lo hi result =
    let inner = sp - {depth} in
    let first = written m inner {st} x in
    let during = written first inner {second} y in
    let p = callee m inner x y omega lo hi in
    let q = bytes-2 during sp z omega result in
    let stable = λ (k : ℕ) (h : inner ≤ k).
        protect first sp {outer} {sub} {second} {read} y k phase-1.0 room h ∙
        protect m sp {outer} {sub} {st} {ld} x k phase-0.0 room h in
    let caller = at_word sp {out} in
    let input = at_word inner {ld} in
    let output = at_word inner {read} in
    let a = (physical-0 sp aligned room).1.3 in
    let b = (physical-1 sp aligned room).1.3 in
    let c = (physical-2 sp aligned room).0.2 in
    (omega, omega, stable,
     load_before 8 8 during caller z input (omega (a, c)) ∙ p.0,
     load_before 8 8 during caller z output (omega (b, c)) ∙ p.1,
     q.0,
     q.1 ∙ unchanged 8 m during inner (sp - 16) stable omega,
     q.2 ∙ unchanged 8 m during inner (sp - 8) stable omega)
"""
