# ARM64 ZeroExtend and the upstream abstract machine

Run `ANTT=/absolute/path/to/antt python3 -B check.py` here with Python 3.10+,
rustc and the [bootstrap mounts](../M7-branches/README.md). The script
generates the concrete theorems in a temporary directory. Checking just
`src` checks the definitions alone.

The reference operation is `execute (ZeroExtend r w) 0 0 s` from
[Machine.antt](../../../compiler/backend/x86/assembler/specs/Machine.antt).
The two dummy arguments are ignored by that instruction. The script checks
that the mounted Machine, Instructions and Encoding modules match the
checkout and imports them directly.

For each of 15 destinations other than Rsp and each of Bits8, Bits16 and
Bits32, the checker obtains one emitted instruction. Two theorems per case
establish that the word has the expected unsigned bitfield encoding and
that its decoded [register step](../M7-bitfield/src/Lib.antt) preserves
`Matches`. This means that for arbitrary initially corresponding states,
all 16 abstract general registers still agree after execution, including
unchanged registers. The projected slot numbered 31 represents SP here.
No checked instruction reads or writes that slot. Negative checks alias
two register homes, change an abstract width and flip the signedness bit.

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
* Rsp needs a multi-instruction sequence through scratch register 16.
  Bits64 emits no instruction and would require a register range
  invariant to equate identity with reduction modulo 2^64.
