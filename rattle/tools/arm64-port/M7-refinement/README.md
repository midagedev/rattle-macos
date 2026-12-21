# ARM64 register operations and the upstream abstract machine

Run `ANTT=/absolute/path/to/antt python3 -B check.py` here with Python 3.10+,
rustc and the [bootstrap mounts](../M7-branches/README.md). The script
generates the concrete theorems in a temporary directory. Checking just
`src` omits the concrete emitter checks.

The reference is `execute` for Mov, ZeroExtend and SignExtend from the original
[Machine.antt](../../../compiler/backend/x86/assembler/specs/Machine.antt).
These instructions ignore the two extra arguments, both set to zero. The
script checks that the mounted Machine, Loaded, Instructions and Encoding
modules match the checkout and imports the upstream model directly.

## Register moves

The harness extracts the register arm of `mov` with the Source enumeration
restricted to Reg. It requires exactly one emitted word for each of the
256 ordered pairs. All 16 self-copies are included. The 225 pairs without
SP must encode ORR with XZR, no shift and the source in Rm. The other
31 pairs must encode ADD immediate with zero offset. In that form field
31 denotes SP. The proof checks the fixed bits and both operands, then
uses a shared theorem for register correspondence after copying. The
copy operation models the architectural effect of these two forms.
Memory and immediate sources are outside this check.

## Extensions

The harness checks all 128 combinations of signedness, register and width.
For each 8-, 16- or 32-bit extension it proves that the emitted bitfield
word matches the expected encoding and the decoded
[register step](../M7-bitfield/src/Lib.antt) preserves `Matches`. All 16
abstract general registers still agree after execution from any initially
corresponding states. Each signed case uses the general `signed-step`
theorem to establish the 64-bit result bound. For Bits64 the script checks
that no bytes were emitted and a shared identity theorem requires the
original destination to fit in 64 bits.

The upstream `InRange` and `CanExecute` predicates impose no additional
restriction on Rsp for these operations. For narrower extensions, the
emitter copies SP into X16, extends there and copies back. The proof checks
both ADD-immediate prefixes including the zero immediate and decodes the
register operands. Slot 31 denotes SP for these copies. X16 is scratch
and outside the correspondence. This does not establish alignment, stack
validity, or that a particular program may safely change SP.

Ten negative claims run together in a second uncached check. Each must
fail in the expected declaration. They change the destination, width,
encoding, signedness, identity bound and source of the final SP copy.
The four move mutations change the ORR zero operand, ORR source, ADD
immediate and SP self-copy destination in the actual word under test.

## Limits

* The harness compiles the relevant unchanged functions extracted from
  [encode.rt](../../../compiler/backend/arm64/assembler/src/encode.rt)
  and the data encoder with rustc. It checks the dispatch text and calls
  the helper directly. Extraction, generated types, Rust execution and
  equivalence to the Rattle build remain assumptions.
* The ARM64 side uses a mathematical model of the decoded instruction.
  There is no proof here of processor execution, flags, memory, PC, code
  loading or control flow. The upstream abstract machine is a reference
  for the register result. Its x86 processor proof does not transfer.
