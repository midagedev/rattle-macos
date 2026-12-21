# Shared typed immediate field

Run `ANTT=/path/to/antt python3 -B check.py` from this directory. Add
`--mir /path/to/arm64_encode.mir --probe /path/to/probe` to also check
the packed MIR trees and the [AST bridge](../M6-ast/bridge.py).

The shared expression in [imm.rt](../../../compiler/backend/arm64/encode/src/imm.rt)
is `0x1000 | (value >> 12) as u32`. The proof uses RattleLanguage's
binary_value on u64 and an i32 strict shift count, cast_value for exact
conversion and u32 BitOr. For every value below 2^24 the cast succeeds
and the shifted value uses at most 12 bits, disjoint from the shift flag.
The low field comes from a typed u64 mask and checked cast.

`arith` returns a single immediate only for a direct or aligned constant.
`split-arith` produces two fields throughout the range. `single-result`
and `split-result` connect the respective returned values to the
[A64Immediate](../M7-immediate/) ADD/SUB model for both widths and any
input. `reconstruct` also checks the sum with the instruction-step decoder.
Both paths reject 2^24 and larger.

The driver checks source guards and optionally exact typed subtree
matches. Python extraction, control-flow correspondence and the
instruction model remain assumptions. The proof concerns these arithmetic
expressions and field effects, not the entire compiled functions.
