# SPDX-License-Identifier: Apache-2.0
"""Instantiate frame semantics with the two successful native paths."""


def frame_proof(phases, sequences):
    sub, st, _ = phases[0]
    _, second, _ = phases[1]
    outer, _, _ = phases[2]
    text = ""
    for name, words in zip(("child", "parent"), sequences, strict=True):
        push, setup, adjust, install, reset, pop = words
        text += f"""
abbrev pub {name} : Sequence
{name} = record {{ push = {push}; setup = {setup}; sub = {adjust};
                  install = {install}; reset = {reset}; pop = {pop} }}
pub {name}-shape : shape {name} ≡ true
{name}-shape = refl
"""
    return text + f"""
pub unwind : (m : Bytes) (sp lr x y : ℕ) → sp % 16 ≡ 0 →
    frame {outer} + frame {sub} ≤ sp → sp < 2 ^ 64 →
    lr < 256 ^ 8 → x < 256 ^ 8 → y < 256 ^ 8 →
    let inner = enter parent sp in
    let saved = pushed child inner m (fp parent sp) lr in
    let during = written (written saved inner {st} x) inner {second} y in
    let restored = load 8 during (fp child inner) in
    (inner ≡ sp - frame {outer})
    × (enter child inner ≡ sp - frame {outer} - frame {sub})
    × (enter child inner % 16 ≡ 0)
    × ((k : ℕ) → inner ≤ k → during k ≡ m k)
    × (restored ≡ fp parent sp)
    × (leave child (fp child inner) ≡ inner)
    × (leave parent restored ≡ sp)
unwind m sp lr x y aligned room fits link lo hi =
    let outer = geometry parent sp parent-shape aligned omega fits in
    let inner = enter parent sp in
    let c = geometry child inner child-shape outer.2 (omega outer.1) (omega outer.1) in
    let saved = pushed child inner m (fp parent sp) lr in
    let first = written saved inner {st} x in
    let during = written first inner {second} y in
    let input = inherited child inner m (fp parent sp) lr (omega outer.0) link in
    let kept = (callee saved inner x y (omega outer.1) lo hi).2 in
    let restored : load 8 during (fp child inner) ≡ fp parent sp =
        ap (load 8 during) c.0 ∙ kept ∙ ap (load 8 saved) (sym c.0) ∙ input in
    let stable : (k : ℕ) → inner ≤ k → during k ≡ saved k =
        λ k h. after 8 first (at_word inner {second}) y k (omega outer.1) ∙
               after 8 saved (at_word inner {st}) x k (omega outer.1) in
    (outer.1, omega (outer.1, c.1), c.2,
     λ k h. stable k h ∙ push_private child inner m (fp parent sp) lr k c.0 (omega outer.1) h,
     restored, c.3, rw restored outer.3)
"""


def link_proof(phases):
    sub, st, _ = phases[0]
    _, second, _ = phases[1]
    outer = phases[2][0]
    return f"""
abbrev pub recovered : Bytes → ℕ → ℕ → ℕ → ℕ → ℕ
recovered m sp lr x y =
    let inner = enter parent sp in
    let saved = pushed child inner m (fp parent sp) lr in
    let during = written (written saved inner {st} x) inner {second} y in
    load 8 during (fp child inner + 8)

pub recover_link : (m : Bytes) (sp lr x y : ℕ) → sp % 16 ≡ 0 →
    frame {outer} + frame {sub} ≤ sp → sp < 2 ^ 64 →
    lr < 256 ^ 8 → x < 256 ^ 8 → y < 256 ^ 8 → recovered m sp lr x y ≡ lr
recover_link m sp lr x y aligned room fits link lo hi =
    let outer = geometry parent sp parent-shape aligned omega fits in
    let inner = enter parent sp in
    let c = geometry child inner child-shape outer.2 (omega outer.1) (omega outer.1) in
    let saved = pushed child inner m (fp parent sp) lr in
    let during = written (written saved inner {st} x) inner {second} y in
    let input = (pair_words m (fp child inner) (fp parent sp) lr (omega outer.0) link).1 in
    let kept = (callee saved inner x y (omega outer.1) lo hi).3 in
    let slot : fp child inner + 8 ≡ inner - 8 = omega (c.0, outer.1) in
    ap (load 8 during) slot ∙ kept ∙ ap (load 8 saved) (sym slot) ∙ input
"""


def branch_proof(phases, trace):
    sub = phases[0][0]
    outer = phases[2][0]
    pc, entry, bl, ret = trace
    return f"""
pub return_to_caller : (s : State ℕ) (m : Bytes) (sp slide x y : ℕ) →
    s.pc ≡ {pc} + slide → s.pc + 4 < 2 ^ 64 →
    sp % 16 ≡ 0 → frame {outer} + frame {sub} ≤ sp → sp < 2 ^ 64 →
    x < 256 ^ 8 → y < 256 ^ 8 →
    let entered = at s ({entry} + slide) ((s.pc + 4) % (2 ^ 64)) in
    let lr = recovered m sp entered.lr x y in
    let leaving = at entered (entered.pc + 64) lr in
    (execute s {bl} ≡ some entered)
    × (lr ≡ s.pc + 4)
    × (resume leaving {ret} ≡ some (at leaving (s.pc + 4) (s.pc + 4)))
return_to_caller s m sp slide x y base bound aligned room fits lo hi =
    let target : target26 s.pc {bl} ≡ {entry} + slide = omega in
    let link = (s.pc + 4) % (2 ^ 64) in
    let entered = at s ({entry} + slide) link in
    let exact : recovered m sp link x y ≡ s.pc + 4 =
        recover_link m sp link x y aligned room fits omega lo hi ∙ omega in
    (ap (λ dst. some (at s dst link)) target, exact,
     ap (λ addr. some (at entered addr addr)) exact)
"""
