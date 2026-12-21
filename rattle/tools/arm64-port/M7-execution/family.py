# SPDX-License-Identifier: Apache-2.0
"""Use the parameterized lemmas without the separate fixed-41 regressions."""


def specialize(here, n):
    def part(name, start=None, end=None):
        source = (here / (name + ".antt")).read_text()
        lo = source.index(start) if start else 0
        return source[lo:source.index(end, lo) if end else None]

    return "\n".join([
        part("AddFlags"), part("Run", end="abbrev pub tick :"),
        part("Slide", end="abbrev pub route :"), part("Leaf"),
        part("Stack", end="-- Enter exactly"),
        part("Stack", "abbrev pub return-for :", "pub linked-return :"),
        part("Literal").replace("with-literal z k t 41", f"with-literal z k t {n}"),
        part("Envelope", end="pub verdict-to-return :"),
        f"""
pub verdict-literal : (z s k f l a b : ℕ) → (g : Bool) → (m : Store) →
    text-end + z ≤ 2 ^ 64 → s < 2 ^ 63 → k + 208 ≤ s →
    let out = run-at z k (entry-at z s f l a b g m) (take 30 child) in
    verdict-result envelope ≡ some (int u8 (pos out.acc))
verdict-literal z s k f l a b g m space low fits =
    result-agrees ∙
    subst⁻¹ (λ (t : Cpu). evaluate (argument caller) (increment callee) ≡ some (int u8 (pos t.acc)))
        (literal-linked z s k f l a b g m space low fits)
        (literal-mir caller z s k f l a b {n} g m space low fits refl omega)
"""])
