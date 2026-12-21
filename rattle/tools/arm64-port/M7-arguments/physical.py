# SPDX-License-Identifier: Apache-2.0
"""Replay argument moves using the operand fields of the two baseline objects."""


def evidence(words, mixed):
    _, _, a, b = words
    first = 8 if mixed else 0
    count = 16 if mixed else 9
    logical = "mixed-entry" if mixed else "word-entry"
    steps = []
    checks = ""
    gp, vf, mem = "(edit x 29 parent)", "d", "initial"

    def bind(name, expr):
        result = f"{name}{len(steps)}"
        steps.append(f"    let {result} = {expr} in")
        return result

    literals = []
    cursor = 11
    for i in range(count):
        literals.append(a[cursor])
        gp = bind("x", f"edit {gp} ({a[cursor]} % 32) (args {i})")
        cursor += 1
        if i < first:
            w = a[cursor]
            vf = bind("d", f"edit {vf} ({w} % 32) ({gp} ({w} / 32 % 32))")
            cursor += 1
        elif i >= first + 6:
            w = a[cursor]
            mem = bind("m", f"store 8 {mem} (sp + unsigned-offset {w}) ({gp} ({w} % 32))")
            cursor += 1
    # Successful BL and guard path. CMP writes flags, ADD SP only updates SP.
    gp = bind("x", f"edit {gp} 30 link")
    mem = bind("m", f"enter sp ({gp} ({b[0]} % 32)) ({gp} ({b[0]} / 1024 % 32)) {mem}")
    gp = bind("x", f"edit {gp} ({b[1]} % 32) fp")
    gp = bind("x", f"edit {gp} ({b[2]} % 32) ({gp} ({b[2]} / 32 % 32) - immediate {b[2]})")
    for i in range(count):
        w, s = b[7+2*i:9+2*i]
        if i < first:
            value = f"{vf} ({w} / 32 % 32)"
        elif i < first + 6:
            value = f"{gp} ({w} / 65536 % 32)"
        else:
            checks += f"""
pub frame-offset-{i} : (fp : ℕ) → fp + unsigned-offset {w} ≡ fp + 16 + (unsigned-offset {w} - 16)
frame-offset-{i} fp = omega
"""
            value = f"load 8 {mem} (fp + 16 + (unsigned-offset {w} - 16))"
        gp = bind("x", f"edit {gp} ({w} % 32) ({value})")
        addr = f"fp - (512 - ({s} / 4096 % 512))"
        mem = bind("m", f"store 8 {mem} ({addr}) ({gp} ({s} % 32))")
    args = "inputs" if mixed else "parameters"
    decoded = "0"
    for i in reversed(range(count)):
        decoded = f"cond (ltb i {i+1}) (movz {literals[i]}) ({decoded})"
    proof = f"""
abbrev pub physical : ℕ → ℕ → ℕ → (ℕ → ℕ) → (ℕ → ℕ) → (ℕ → ℕ) → Bytes → Bytes
physical sp parent link args x d initial =
    let fp = sp - 16 in
{chr(10).join(steps)}
    {mem}

pub physical-entry : (sp parent link : ℕ) (args x d : ℕ → ℕ) (initial : Bytes) →
    physical sp parent link args x d initial ≡ {logical} sp parent link args initial
unfolding save save-mixed pack
physical-entry sp parent link args x d initial = refl

abbrev pub decoded : ℕ → ℕ
decoded i = {decoded}

pub original-entry : (sp parent link : ℕ) (x d : ℕ → ℕ) (initial : Bytes) →
    physical sp parent link decoded x d initial ≡ {logical} sp parent link {args} initial
unfolding save save-mixed pack
original-entry sp parent link x d initial = refl
"""
    old = f"edit (edit x 29 parent) ({a[11]} % 32) (args 0)"
    new = f"edit (edit x 29 parent) ({a[11] + 1} % 32) (args 0)"
    return checks + proof, [(old, new, "physical-entry")]


def plan(words, mixed):
    _, _, a, b = words
    count = 16 if mixed else 9
    kinds = "(ltb i 9) || (eqb i 15)" if mixed else "false"
    claims = f"""
abbrev pub signature : ℕ → Bool
signature i = {kinds}
"""
    bad = []
    for i in range(count):
        read = b[7+2*i]
        if mixed and i < 8:
            write = f"{a[12+2*i]} % 32"
            fetch = f"{read} / 32 % 32"
        elif i < count - (2 if mixed else 3):
            write = f"8 + {a[19+i if mixed else 11+i]} % 32"
            fetch = f"8 + {read} / 65536 % 32"
        else:
            write = f"14 + unsigned-offset {a[6+2*i]} / 8"
            fetch = f"14 + (unsigned-offset {read} - 16) / 8"
        claims += f"""
pub plan-{i} : (slot signature {i} ≡ {write}) × (slot signature {i} ≡ {fetch})
unfolding used
plan-{i} = (refl, refl)
"""
        if i == count-1:
            old = f"slot signature {i} ≡ {fetch}"
            bad.append((old, old + " + 1", f"plan-{i}"))
    claims += f"""
pub plan-replay : (sp parent link : ℕ) (args initial x d : ℕ → ℕ) (m : Bytes) →
    let bank = allocate signature args initial {count} in
    let stack = pack ({count} - used signature {count} - 6) sp (word-bank bank) m in
    physical sp parent link args x d m ≡
        planned-save signature bank {count} (sp - 16) (enter sp parent link stack)
unfolding used allocate pack planned-save
plan-replay sp parent link args initial x d m = refl
"""
    return claims, bad
