# SPDX-License-Identifier: Apache-2.0
"""Translate straight-line baseline words into byte expressions for AnTT."""


def lanes(words, frame):
    stack = {}
    reg = {}
    shift = None
    for w in words:
        if w == 0xaa0003e6:
            reg[6] = list(range(8))
        elif w in (0xd3407cc6, 0xd3401cc6):
            n = 4 if w == 0xd3407cc6 else 1
            reg[6] = reg[6][:n] + [None]*(8-n)
        elif w in (0x9ac324c6, 0x9ac320c6):
            if shift is None or shift >= 64 or shift % 8:
                raise ValueError("invalid shift")
            k = shift // 8
            x = reg[6]
            reg[6] = x[k:] + [None]*k if w == 0x9ac324c6 else [None]*k + x[:8-k]
        elif w == 0xaa1100c6:
            reg[6] = list(zip(reg[6], reg[17]))
        elif w == 0xea0600df:
            continue  # No instruction in this body reads flags.
        elif w & 0xffc003ff == 0xd10003a6:
            reg[6] = ["address"]*8
        elif w & 0xffe0001f == 0xd2800003:
            shift = (w >> 5) & 65535
        elif w & 0xffe00fff in (0x380003a6, 0x384003a6, 0xf80003a6, 0xf84003a6, 0xf84003b1):
            size = 8 if w >> 30 == 3 else 1
            base = ((w >> 12) & 511) - 512
            if not -min(frame, 256) <= base <= -size:
                raise ValueError("access outside local frame")
            r = w & 31
            if w & (1 << 22):
                reg[r] = [stack.get(base+i, "unknown") for i in range(size)] + [None]*(8-size)
            else:
                for i in range(size):
                    stack[base+i] = reg[r][i]
        else:
            raise ValueError(hex(w))
    return reg[6]


def expr(node):
    if node is None:
        return 0, "0", "(cleared input)"
    if isinstance(node, int):
        return 1 << node, f"(input {node})", f"(origin input {node})"
    if not isinstance(node, tuple):
        raise ValueError(f"unresolved baseline byte {node}")
    a, x, left = expr(node[0])
    b, y, right = expr(node[1])
    return a | b, f"(bit_or {x} {y})", f"(join input {a} {b} {x} {y} {left} {right})"


def witness(name, result, size, reverse, op, transfer):
    chunks = []
    for i in range(8 if name.startswith("unpack") else size):
        tag, value, sound = expr(result[i])
        label = name.replace("_", "-") + "-lane-" + str(i)
        source = size - 1 - i if reverse else i
        if i >= size:
            proof = f"{sound} 0 (λ j h. grind (zero-test_bit j, h))"
        else:
            proof = f"accept input {source} {tag} {value} {sound} refl"
        chunks.append(f"""
pub {label} : (input : ℕ → ℕ) →
    execute {op} {transfer} input {i} ≡ some {value}
unfolding test_bit
{label} input = ap some (sym ({proof}))
""")
    return "".join(chunks)
