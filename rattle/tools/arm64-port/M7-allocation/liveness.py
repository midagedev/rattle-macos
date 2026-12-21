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
        steps.extend([(f"({st} % 32)", f"({frame} + distance {st})"),
                      (f"({frame} + distance {ld})", f"({ld} % 32)")])

    unary(move, 16)
    unary(narrow)
    spill(0, 32)
    unary(add)
    spill(1, 32)
    unary(mask)
    spill(2, 544)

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
    live = ["0", "6", "6", f"(32 + distance {phases[0][1]})", "6", "6",
            f"(32 + distance {phases[1][1]})", "6", "6",
            f"(544 + distance {phases[2][1]})", "6"]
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
