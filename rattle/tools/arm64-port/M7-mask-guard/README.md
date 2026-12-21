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

## General AnTT admission proof

Run `ANTT=/absolute/path/to/antt python3 -B M7-mask-guard/proof.py` from
the same directory. This checks 25 declarations and requires rejection
of twelve false claims. No Rattle compiler build is needed.

* `decodes` models the decoder's success condition using the highest
  power of two in N concatenated with the six complemented imms bits.
  `table` proves agreement for all 256 combinations of sf, N and imms.
  `legality` lifts that result to every 32-bit word by field extraction.
  Rotation has no effect on whether the mask exists.
* `sweep` uses [LogicalImmediate.encode](../M7-logic-imm/src/Lib.antt)
  to prove the exact Boolean result for every combination in the native
  sweep. Both registers must be below 18, opcode below 3, and the
  [LogicalImmediate.legal](../M7-logic-imm/src/Lib.antt) predicate true.
  `direct-admitted` accepts every `Fields` witness used by the existing
  direct instruction theorem, whose register bounds are stricter.
* `exact-field` computes agreement at all 8,192 fields between the
  decoder model and [A64Refinement.logical](../M7-refinement/src/Lib.antt).
  One masks and rotates a run of ones, truncating the left shift to u64,
  then fills 64 bits with at most five doublings. The other uses arithmetic
  rotation and a replication factor. `exact-word` extracts the same bits
  from arbitrary instructions and proves the W/X width restriction.
  Reserved fields remain excluded by the separate legality proof.
* `selected-run` proves admission and the complete register map for AND,
  ORR or EOR, including both literal positions. Its premise is the
  [native selector](../M6-o3/select.rt) check modeled by `round-trip`,
  extracting bits 10–22 of the packed word, requiring successful decoding
  and comparing with the original Mid literal. It applies to data
  registers 0–15. The adapter also allows scratch registers 16–17.

Pass `--object /path/to/o3.o` or set `M6_O3_OBJECT` for the 48 direct
immediate cases from [M7-logic-imm](../M7-logic-imm/check.py). The witnesses
check the exact instruction and RET, discharge the decoded-literal equality
and instantiate the register theorem. The other 48 cases use register
fallback and remain covered by M7-logic-imm.

The theorem applies when the packed instruction passes that check. Encoder
completeness and the behavior of the fallback remain outside its scope.
The artifact check relies on the fixture's symbol order and
literal manifest. The native sweep links the formal decoder model to the
Rattle implementation by testing. The AnTT check uses the project's native
numeric extensions.
