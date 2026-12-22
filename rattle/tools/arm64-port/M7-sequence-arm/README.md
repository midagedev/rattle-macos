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

## Execute the composed proof

Add `--execute-proof` to discharge the generic return assumptions with
M7-sequence-leaf's six interpreter families, using the selected functions
from the signed build. This checks the exact packed entry and call table
via SequenceProof. The portable `exact` declaration binds the operation,
arity, item offset and name of each call witness. The typed MIR meaning
proof remains a separate step in the native validator.

SequenceArmRun invokes the appropriate leaf at each BL using the prepared
arguments, decoded continuation, caller FP and call SP. Its induction
permits arbitrary incoming scratch values and an arbitrary initial store.
It uses the callee's actual returned CPU and memory for the two adjacent
spill/reload pairs. Passing the branch transfers the updated memory to
the next call. The final value also goes through a spill. LDP/RET recover
the saved FP and LR. `executed` proves PC and LR equal the incoming LR,
SP and FP are restored, X6 equals the success byte, and the word store
is unchanged above or at the incoming SP and below SP − frame − 80.
This range includes the caller's 16-byte save, its locals, and up to
64 bytes touched by the callee. The only live registers modeled at
caller exit are PC, SP, FP, LR and X6.

Stage `run_source(names)` as SequenceArmRun after Oracle and SequenceARM.
For native validation `run_join(count)` supplies VSequenceReturn after
VSequenceLeaf. Use the number of call occurrences, including repetitions.

## Mapped calls

`--execute-proof` also checks the mapped execution. SequenceArmMapped
checks that the root has the entry position and name used by SequenceProof,
and relates every occurrence to its retained row by MIR offset, ID, name
and address. For each BL it decodes the displacement again, proves that
the physical destination and return address under the common slide fit
in 64 bits, invokes the leaf interpreter on the shifted fetch, then checks
the physical continuation before resuming the caller. Its internal caller
cursor uses relative word indices. The result of `mapped-execution` includes
the exact test bindings and the same register and memory postconditions.

Stage `mapped_source(names, manifest)` after OracleMapped, SequenceArmRun
and SequenceProof. Stage native `mapped_join()` after VSequenceReturn and
VSequenceArmMapped. Run `python3 -B mapped_controls.py WORK` against a
retained portable `--execute-proof --work WORK` project. A private copy
must reject a displaced MIR root, wrong target, missing slide and wrong LR.
