# M7.7 — ARM64 boolean result selection

Run `"$ANTT" check --no-cache -j 1 --no-advice src/Lib.antt` from this
directory with the existing assembler proof mounts available.

For EQ, NE, HS, LO, HI, LS, GE, LT, GT and LE, the declarations
`cc-0` through `cc-3` and `cc-8` through `cc-13` certify the four
instruction words involved in this substitution.

| Original | Replacement |
| --- | --- |
| CSET W17, cc | CSET W6, cc |
| BFXIL X6, X17, #0, #8 | |
| UBFX X6, X6, #0, #8 | |

The condition field of CSINC uses the inverted condition. The proof
decodes this field and invokes `A64Branches.opposite` with all four NZCV
inputs. The exact BFXIL word preserves the incoming high bytes of X6,
then UBFX discards them. Both sequences return the same zero or one in
X6 for every incoming register map. They preserve NZCV, agree on every
register except X17 and advance the PC by 12 and 4 bytes respectively.

The semantics specialize CSINC to two zero sources and the bitfield
operations to the certified low-byte forms. The observations cover
general registers, flags and a linear PC in a non-wrapping code span.
Applying the rewrite requires X17 to be dead at the exit, no incoming
control transfer to an interior instruction, and relocation of subsequent
code and references. This local theorem does not establish those
conditions, the emitter's choice of words or actual hardware behavior.
