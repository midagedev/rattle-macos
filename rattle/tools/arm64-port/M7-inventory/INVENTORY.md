# Native ARM64 encoding inventory

110 functions in 6 files across 47 review groups.
71 public word encoders, 31 public helpers and 8 private helpers.
Links identify related work only. See [scope and limitations](README.md).

| Module | Kind | Group | Declarations | Related evidence |
| --- | --- | --- | --- | --- |
| branch | word | Direct B and BL | [`branch`](../../../compiler/backend/arm64/encode/src/branch.rt#L45) | [steps](../M7-steps/README.md), [addends](../M7-addends/README.md) |
| branch | word | Conditional B | [`branch_cond`](../../../compiler/backend/arm64/encode/src/branch.rt#L50) | [mir-edge](../M7-mir-edge/README.md) |
| branch | word | Register and bit tests | [`compare_branch`](../../../compiler/backend/arm64/encode/src/branch.rt#L55), [`test_branch`](../../../compiler/backend/arm64/encode/src/branch.rt#L61) | [test-branch](../M7-test-branch/README.md) |
| branch | word | Indirect transfer | [`branch_reg`](../../../compiler/backend/arm64/encode/src/branch.rt#L67), [`ret`](../../../compiler/backend/arm64/encode/src/branch.rt#L76) | [long-call](../M7-long-call/README.md) |
| branch | word | Exceptions | [`exception`](../../../compiler/backend/arm64/encode/src/branch.rt#L80) | [compose](../M7-compose/README.md) |
| branch | word | Undefined instruction | [`udf`](../../../compiler/backend/arm64/encode/src/branch.rt#L91) | — |
| branch | word | Hints | [`hint`](../../../compiler/backend/arm64/encode/src/branch.rt#L96), [`nop`](../../../compiler/backend/arm64/encode/src/branch.rt#L100) | [steps](../M7-steps/README.md) |
| branch | word | Synchronization and system registers | [`barrier`](../../../compiler/backend/arm64/encode/src/branch.rt#L105), [`system_read`](../../../compiler/backend/arm64/encode/src/branch.rt#L115), [`system_write`](../../../compiler/backend/arm64/encode/src/branch.rt#L120) | — |
| data | helper | Opcode fields | [`arith_bits`](../../../compiler/backend/arm64/encode/src/data.rt#L81), [`logic_bits`](../../../compiler/backend/arm64/encode/src/data.rt#L91), [`pc_relative`](../../../compiler/backend/arm64/encode/src/data.rt#L177) | — |
| data | word | Immediate arithmetic | [`arith_imm`](../../../compiler/backend/arm64/encode/src/data.rt#L103) | [instruction-step](../M7-instruction-step/README.md) |
| data | word | Immediate logic | [`logic_imm`](../../../compiler/backend/arm64/encode/src/data.rt#L108) | [refinement](../M7-refinement/README.md) |
| data | word | Wide moves | [`move_wide`](../../../compiler/backend/arm64/encode/src/data.rt#L113) | [compose](../M7-compose/README.md), [refinement](../M7-refinement/README.md) |
| data | word | Non-wrapping bitfield extracts | [`bitfield`](../../../compiler/backend/arm64/encode/src/data.rt#L122), [`ubfx`](../../../compiler/backend/arm64/encode/src/data.rt#L161), [`sbfx`](../../../compiler/backend/arm64/encode/src/data.rt#L165) | [bitfield](../M7-bitfield/README.md), [refinement](../M7-refinement/README.md) |
| data | word | Extraction, shifts and insertion | [`extr`](../../../compiler/backend/arm64/encode/src/data.rt#L133), [`lsl_imm`](../../../compiler/backend/arm64/encode/src/data.rt#L139), [`lsr_imm`](../../../compiler/backend/arm64/encode/src/data.rt#L145), [`asr_imm`](../../../compiler/backend/arm64/encode/src/data.rt#L150), [`ror_imm`](../../../compiler/backend/arm64/encode/src/data.rt#L155), [`bfi`](../../../compiler/backend/arm64/encode/src/data.rt#L170) | [insert](../M7-insert/README.md), [refinement](../M7-refinement/README.md), [shift-machine](../M7-shift-machine/README.md) |
| data | word | PC-relative address | [`adr`](../../../compiler/backend/arm64/encode/src/data.rt#L183) | [pc-relative](../M7-pc-relative/README.md) |
| data | word | Page-relative address | [`adrp`](../../../compiler/backend/arm64/encode/src/data.rt#L187) | [pages](../M7-pages/README.md), [pc-relative](../M7-pc-relative/README.md) |
| data | word | Register logic | [`logic_reg`](../../../compiler/backend/arm64/encode/src/data.rt#L194) | [refinement](../M7-refinement/README.md) |
| data | word | Shifted register arithmetic | [`arith_reg`](../../../compiler/backend/arm64/encode/src/data.rt#L216) | [products](../M7-products/README.md), [refinement](../M7-refinement/README.md) |
| data | word | Extended or carry arithmetic | [`arith_ext`](../../../compiler/backend/arm64/encode/src/data.rt#L228), [`carry`](../../../compiler/backend/arm64/encode/src/data.rt#L240) | [refinement](../M7-refinement/README.md) |
| data | word | One to three source operations | [`two_source`](../../../compiler/backend/arm64/encode/src/data.rt#L244), [`one_source`](../../../compiler/backend/arm64/encode/src/data.rt#L257), [`three_source`](../../../compiler/backend/arm64/encode/src/data.rt#L270), [`mul`](../../../compiler/backend/arm64/encode/src/data.rt#L284) | [shifts](../M7-shifts/README.md), [refinement](../M7-refinement/README.md), [count](../M7-count/README.md), [shift-machine](../M7-shift-machine/README.md) |
| data | word | Conditional selection and comparison | [`select`](../../../compiler/backend/arm64/encode/src/data.rt#L288), [`cset`](../../../compiler/backend/arm64/encode/src/data.rt#L299), [`csetm`](../../../compiler/backend/arm64/encode/src/data.rt#L304), [`cond_compare`](../../../compiler/backend/arm64/encode/src/data.rt#L309) | [refinement](../M7-refinement/README.md) |
| data | word | Register moves | [`mov_reg`](../../../compiler/backend/arm64/encode/src/data.rt#L324), [`mov_sp`](../../../compiler/backend/arm64/encode/src/data.rt#L329) | [compose](../M7-compose/README.md), [refinement](../M7-refinement/README.md) |
| data | word | Register comparison | [`cmp_reg`](../../../compiler/backend/arm64/encode/src/data.rt#L333) | [flags](../M7-flags/README.md) |
| float | word | Binary scalar arithmetic | [`float_two`](../../../compiler/backend/arm64/encode/src/float.rt#L63) | [fp-arith](../M7-fp-arith/README.md) |
| float | word | Other scalar operations | [`float_one`](../../../compiler/backend/arm64/encode/src/float.rt#L78), [`float_compare`](../../../compiler/backend/arm64/encode/src/float.rt#L98), [`float_select`](../../../compiler/backend/arm64/encode/src/float.rt#L105), [`float_three`](../../../compiler/backend/arm64/encode/src/float.rt#L109), [`float_imm`](../../../compiler/backend/arm64/encode/src/float.rt#L120) | — |
| float | word | Conversion and bit transfer | [`convert`](../../../compiler/backend/arm64/encode/src/float.rt#L126) | [fp](../M7-fp/README.md) |
| float | word | Byte operations | [`count_bytes`](../../../compiler/backend/arm64/encode/src/float.rt#L149), [`add_bytes`](../../../compiler/backend/arm64/encode/src/float.rt#L154) | [count](../M7-count/README.md) |
| float | word | Vector XOR | [`vector_eor`](../../../compiler/backend/arm64/encode/src/float.rt#L163) | [simd](../M7-simd/README.md) |
| float | word | Other vector logic | [`vector_orr`](../../../compiler/backend/arm64/encode/src/float.rt#L159), [`vector_zero`](../../../compiler/backend/arm64/encode/src/float.rt#L168) | — |
| float | word | Lane transfers | [`move_high`](../../../compiler/backend/arm64/encode/src/float.rt#L143), [`insert_d`](../../../compiler/backend/arm64/encode/src/float.rt#L173), [`extract_d`](../../../compiler/backend/arm64/encode/src/float.rt#L178) | — |
| memory | helper | Address and opcode fields | [`scale`](../../../compiler/backend/arm64/encode/src/memory.rt#L74), [`access_bits`](../../../compiler/backend/arm64/encode/src/memory.rt#L85), [`nine`](../../../compiler/backend/arm64/encode/src/memory.rt#L104), [`index_bits`](../../../compiler/backend/arm64/encode/src/memory.rt#L123), [`ordered`](../../../compiler/backend/arm64/encode/src/memory.rt#L187) | — |
| memory | word | Scaled memory | [`load_store_scaled`](../../../compiler/backend/arm64/encode/src/memory.rt#L100) | [pages](../M7-pages/README.md) |
| memory | word | Signed displacement | [`load_store_unscaled`](../../../compiler/backend/arm64/encode/src/memory.rt#L109) | [compose](../M7-compose/README.md) |
| memory | word | Indexed and selected forms | [`load_store_post`](../../../compiler/backend/arm64/encode/src/memory.rt#L114), [`load_store_pre`](../../../compiler/backend/arm64/encode/src/memory.rt#L119), [`load_store_reg`](../../../compiler/backend/arm64/encode/src/memory.rt#L133), [`load_store_offset`](../../../compiler/backend/arm64/encode/src/memory.rt#L139) | [addressing](../M7-addressing/README.md) |
| memory | word | Literal loads | [`load_literal`](../../../compiler/backend/arm64/encode/src/memory.rt#L148) | [literal](../M7-literal/README.md) |
| memory | word | Pair memory | [`pair`](../../../compiler/backend/arm64/encode/src/memory.rt#L162) | [compose](../M7-compose/README.md) |
| memory | word | Acquire and release | [`load_acquire`](../../../compiler/backend/arm64/encode/src/memory.rt#L192), [`store_release`](../../../compiler/backend/arm64/encode/src/memory.rt#L197) | [atomic](../M7-atomic/README.md) |
| memory | word | Exclusive operations | [`load_exclusive`](../../../compiler/backend/arm64/encode/src/memory.rt#L202), [`store_exclusive`](../../../compiler/backend/arm64/encode/src/memory.rt#L207) | [exclusive](../M7-exclusive/README.md) |
| memory | word | Compare and swap | [`compare_swap`](../../../compiler/backend/arm64/encode/src/memory.rt#L213) | [atomic](../M7-atomic/README.md), [cas](../M7-cas/README.md) |
| memory | word | Other atomic operations | [`atomic`](../../../compiler/backend/arm64/encode/src/memory.rt#L220) | — |
| imm | helper | Logical bitmasks | [`ones`](../../../compiler/backend/arm64/encode/src/imm.rt#L15), [`low`](../../../compiler/backend/arm64/encode/src/imm.rt#L20), [`rotate`](../../../compiler/backend/arm64/encode/src/imm.rt#L25), [`bitmask`](../../../compiler/backend/arm64/encode/src/imm.rt#L37), [`bitmask_value`](../../../compiler/backend/arm64/encode/src/imm.rt#L84) | [refinement](../M7-refinement/README.md) |
| imm | helper | Immediate arithmetic | [`arith`](../../../compiler/backend/arm64/encode/src/imm.rt#L121), [`split_arith`](../../../compiler/backend/arm64/encode/src/imm.rt#L138) | [offset](../M7-offset/README.md) |
| imm | helper | Constant materialization | [`half`](../../../compiler/backend/arm64/encode/src/imm.rt#L169), [`wide_moves`](../../../compiler/backend/arm64/encode/src/imm.rt#L174), [`materialize`](../../../compiler/backend/arm64/encode/src/imm.rt#L236) | [refinement](../M7-refinement/README.md) |
| imm | helper | Signed fields and branch offsets | [`fits_signed`](../../../compiler/backend/arm64/encode/src/imm.rt#L256), [`signed_field`](../../../compiler/backend/arm64/encode/src/imm.rt#L262), [`words`](../../../compiler/backend/arm64/encode/src/imm.rt#L267), [`branch26`](../../../compiler/backend/arm64/encode/src/imm.rt#L279), [`branch19`](../../../compiler/backend/arm64/encode/src/imm.rt#L284), [`branch14`](../../../compiler/backend/arm64/encode/src/imm.rt#L289), [`adr`](../../../compiler/backend/arm64/encode/src/imm.rt#L294), [`adrp`](../../../compiler/backend/arm64/encode/src/imm.rt#L303) | [branches](../M7-branches/README.md), [addends](../M7-addends/README.md), [pages](../M7-pages/README.md) |
| imm | helper | Memory offsets | [`offset_form`](../../../compiler/backend/arm64/encode/src/imm.rt#L328), [`pair`](../../../compiler/backend/arm64/encode/src/imm.rt#L347) | [addressing](../M7-addressing/README.md) |
| imm | helper | Floating point immediates | [`float8`](../../../compiler/backend/arm64/encode/src/imm.rt#L363), [`float8_single`](../../../compiler/backend/arm64/encode/src/imm.rt#L382) | — |
| lib | helper | Fields, registers and conditions | [`field`](../../../compiler/backend/arm64/encode/src/lib.rt#L89), [`reg`](../../../compiler/backend/arm64/encode/src/lib.rt#L95), [`sf`](../../../compiler/backend/arm64/encode/src/lib.rt#L101), [`size_bits`](../../../compiler/backend/arm64/encode/src/lib.rt#L105), [`cond_bits`](../../../compiler/backend/arm64/encode/src/lib.rt#L109), [`invert`](../../../compiler/backend/arm64/encode/src/lib.rt#L131), [`shift_bits`](../../../compiler/backend/arm64/encode/src/lib.rt#L152), [`extend_bits`](../../../compiler/backend/arm64/encode/src/lib.rt#L161), [`ftype`](../../../compiler/backend/arm64/encode/src/lib.rt#L175) | — |

## Reviewed source digests

- `branch.rt` · `f8e71b918d314bf3121c28a6ac49453a84dd886114771988550b6137d314cf25`
- `data.rt` · `827e0f638c05281bc930a1325530a54c3caf5e70a92708cfbf591baa840eaf37`
- `float.rt` · `cb610c2f65c308e3d15212ba037563777245295abd78b0ed966d984f88d7c1bf`
- `imm.rt` · `b669c601a6507630331e3f567b4f55c64027b16bfa2008f0143e6dae259b4dd5`
- `lib.rt` · `9ce79865d643734bdb760fb9a6ae0cb33a11a6c82f4904f3f6e017d615f05342`
- `memory.rt` · `435f539aa71f7553d86bb52c093ddc4042b5f7dbe2084d9c9fb21a13da15f113`
