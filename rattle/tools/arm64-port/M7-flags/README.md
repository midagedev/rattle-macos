# M7.1 · Integer comparisons and stack guard

Run `ANTT=/absolute/path/to/antt python3 -B check.py` with the
[bootstrap mounts](../M7-branches/). The checker also challenges the
condition codes, strictness, signedness, stack limit, V, overflow boundary
and sign bit.

`test` uses the bootstrap encoder's `condition_code` and the existing
[branch condition evaluator](../M7-branches/) on the modeled CMP flags.
The following results hold for any two 64-bit operands.

| Theorem | Branches | Meaning for CMP x, y |
| --- | --- | --- |
| `equality` | EQ, NE | x = y, x ≠ y |
| `unsigned-order` | HS, LO, HI, LS | unsigned x ≥ y, x < y, x > y, x ≤ y |
| `signed-order` | GE, LT, GT, LE | signed x ≥ y, x < y, x > y, x ≤ y |

For any two 64-bit words, `rank` maps signed order onto natural order by
rotating the unsigned range by 2^63. Thus INT64_MIN maps to zero, −1 to
2^63 − 1, zero to 2^63 and INT64_MAX to 2^64 − 1. `signed-ge` proves
that GE agrees with this order even when subtraction overflows.
`signed-overflow` proves V exactly when the mathematical difference
lies outside [−2^63, 2^63). `full-flags` relates N to signed less-than
corrected for V, Z to equality and C to unsigned no-borrow.

`short-equality`, `short-unsigned-order` and `short-signed-order` prove
the same for CMP of two W registers, whose flags come from 32 bits.
`negative-operand` and `short-negative-operand` prove that CMN x, #n, for
n from 1 to 4095, sets the four flags as CMP with 2^64 − n or 2^32 − n does.

For two addresses below 2^63, `flags` derives the negative, zero,
no-borrow and signed-overflow flags of 64-bit CMP. The subtraction wraps
modulo 2^64. The operands can differ by at most 2^63 − 1, so V is clear.
`compare` uses the existing condition evaluator for GE (code 10).
`guard` applies that result to the [native frame](../M7-compose/).
With initial SP at least 112, subtracting 16 and then 96 before comparing
against X27 permits the branch exactly when X27 + 112 ≤ SP.

This theorem assumes the stated subtraction and flag semantics. Decoding,
the initial stack save and exception delivery are
separate obligations.
