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
