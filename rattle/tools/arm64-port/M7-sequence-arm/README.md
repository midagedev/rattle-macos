# Checking a baseline caller with many literal tests

From tools/arm64-port, with ANTT set to the checker, run

```sh
python3 -B M7-sequence-arm/check.py /path/to/sample --mutations
```

Keep the adjacent `sample.build/prove` directory and retained RTO paths.
`--work` accepts a new directory to retain the AnTT project. The checker
does not run the executable. It verifies the signature and rebuilds the
ARM64 instruction list from M7-rto-many. Its final batch is the MIR root,
ending before LC_MAIN. In AnTT, the signed bytes fetched under any fitting
four-byte-aligned slide must equal the list used by the decoder.

## Portable contract

`render(names, functions, manifest)` supplies the SequenceARM source.
Stage it after SequenceMir, ManyModel and ManyLayout. The checker takes
the sequence from the staged `SequenceMir.tests` and `success`. The Python
manifest is a proposal. To bind it to MIR syntax and the denotation use
the independent M7-sequence-mir proofs.

* `header` checks the signed guard and the exact prologue including the
  stack-overflow destination. Stack alignment, signed address range and
  room for the frame, 16-byte saves and 128 bytes below the call SP are
  explicit premises. Only the successful guard path is executed.
* `checked` decodes the caller in forward blocks. It reads MOVZ/MOVN,
  a restricted nonwrapping ORR immediate and MOVK constants, decodes BL
  targets and continuation PCs, checks result truncation, paired
  spills/reloads, CMP/CMN, CSET/BFXIL/UBFX and conditional branches.
  Both short negative displacements and register-indexed spills must be
  aligned within this frame. A failure branch can pass through two direct
  forward jumps to a shared MOV/epilogue. Its error code and the final
  success return are checked. Unsupported paths reject the certificate.
* `validated R rs z s k` combines this with a typed return obligation
  at **each** call. In `Trace` the relation R is applied at the decoded BL
  destination, prepared register values and decoded comparison constant.
  `rs` supplies these facts for the tests. Unary calls use zero for the
  ignored X1 parameter. The generic theorem is conditional on these facts.
  No return value is established just by checking a comparison instruction.

This is a restricted block semantics. PCs inside the model are unslid.
Memory is private, word-addressed, readable and writable, with no concurrent
interference. Darwin entry and process exit are outside this caller.
The eight rejection tests alter operand bits, target, link, reload offset,
condition, conditional branch, failure path and expected success. They
operate on copies of the word list or expectation in the proof.
