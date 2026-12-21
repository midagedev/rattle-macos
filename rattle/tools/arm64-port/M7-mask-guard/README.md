# Logical immediate guard on Apple Silicon

Run from `tools/arm64-port` with the native compiler used by the M6-o3
build store. The optional flag compiles four extra negative controls.

```sh
RATTLE_BIN=/absolute/path/to/rattle python3 -B M7-mask-guard/check.py --mutations
```

The program appends the fixture to a temporary copy of
[adapter.rt](../M6-abi/adapter.rt) so it can invoke the private
`data_word` guard directly. It compares the guard with the compiler's
mask decoder and the expected register policy. The Python oracle separately
constructs every legal logical immediate by enumerating element sizes,
nonempty runs shorter than one element, and all 64 rotations, including
aliases. It compares the exact decoded value for every field. Zero marks
a reserved field because a legal mask always has a set bit.

| Width | Legal fields | Reserved | Distinct masks |
| --- | ---: | ---: | ---: |
| W | 3,648 | 4,544 | 1,302 |
| X | 7,680 | 512 | 5,334 |

The sweep checks all 67,108,864 combinations of width, opcode, 13-bit
field, Rn and Rd. AND, ORR and EOR require both registers in 0–17.
The adapter excludes ANDS even with a legal mask. That policy accepts
11,010,816 words. The mutation tests independently admit register 18 in
each role, drop N, or admit ANDS. Each must fail at the predicted first
instruction word.

This is an exhaustive executable comparison for the logical immediate
encoding family. The instruction words are inputs to a predicate and are
never executed. The test does not establish correctness of the enclosing
function, ABI or compiler, and is independent of any AnTT proof.
