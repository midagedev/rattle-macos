# M7.7 · Scalar FP spill removal

[The selector](../M6-native/scalar.rt) shortens a leaf that computes one
FADD, FSUB, FMUL or FDIV in single or double precision. It retains the
operation, operand order, frame guard, result normalization and both
FMOV writes to D0 and D1.

Run the eight template checks with one AnTT worker:

```sh
ANTT=/path/to/antt python3 -B check.py
```

For actual ARM64 objects on macOS, supply two native O3 compilers from
before and after scalar selection. This builds only a small eight-leaf
fixture with each compiler. The original must be the whole-program O3
input before this local rewrite. A plain `--baseline` build can have
different frames and thunks.

```sh
ANTT=/path/to/antt python3 -B check.py --compilers /path/to/before /path/to/after
ANTT=/path/to/antt python3 -B check.py --objects /path/to/before.o /path/to/after.o
```

Compiler mode also checks each serialized object before Mach-O linking.
The fixture must contain a unique length-prefixed code sequence for each
operation, followed by one relocation at byte 20. The original 100-byte
and 92-byte instruction sequences each have a trailing zero word for
alignment. The shortened sequences use 64 and 60 bytes respectively,
so only the double-precision form needs that trailing word. Both bodies
occupy 64 bytes. This is a fixture fingerprint of the serialized bytes.
It is not a general relocation parser.

Object mode accepts focused probes containing at least one matching
`app::` leaf per precision. The eight-leaf compiler mode requires every
expected symbol and operation. Python reads text and symbols with otool
and nm. The generated AnTT checks compare every word from entry through
RET against the fixed templates and check that each B at entry +20
resolves to its own object's `_overflow`. These resolved branches can have
different displacements. Without object inputs the script uses synthetic
branches and instruction templates only.

## Claim and boundary

[The byte proof](src/Lib.antt) starts with arbitrary incoming Q0/Q1 bits
and 64-bit FP and link values. The frame lemma requires an aligned low-half
entry SP with 64 bytes available and X27 at or below the final SP. On
that path the old body stores normalized arguments 24 and 32 bytes below
FP, reloads both, then spills and reloads the result 40 bytes below FP.
Each operation is an opaque function of its exact instruction word and
two ordered bit patterns. The specialized result theorem uses the two
actual opcode words. No floating-point identities, conversion to reals,
commutativity or assumptions about NaN payloads are needed.

The proof checks the common operands, X3/D1, X6/D0, SP restoration and
both FP/LR reloads. Both widths write D1 from X3 so the high half of Q1
is cleared even on f64. The final D0 write likewise clears the upper
half of Q0. The old and new private spill bytes may differ. There is
no memory equality claim for those bytes.

The instruction-to-operation mapping and FMOV semantics are trusted.
The result assumes a normally returning scalar operation in the same
FP environment, valid private stack memory, ordinary entry, no
interference and no external jumps into the body. The checks do not
model floating-point exceptions, trap state, unwind metadata, a full
ARM64 interpreter, or the selector implementation for arbitrary input.
Ten negative proofs change operand order, opcode, reloads, LR storage,
normalization, guard, frame offset, alignment and the source register field.
Six more certificate mutations drop D1 restoration, change FSUB to FADD
or redirect the overflow branch in each precision.
