# M7.8 · A baseline call, byte increment and return

Run `ANTT=/absolute/path/to/antt python3 -B check.py` with the generated
[mounts](../M7-branches/README.md). Optionally pass the unstripped native
executable from [M7-path](../M7-path/) and optionally the verdict MIR as
a second argument, for example `python3 -B check.py "$work/p" "$work/p.build/prove/p.mir"`.
Without the verdict the checker uses recorded MIR bodies. The checker
reads its Mach-O symbols and text without running it. The reference trace
came from the baseline build of `tests/rattle-mac/prove-std.crates`.

| Address before image slide | Recorded operation |
| --- | --- |
| 0x10000408c | Set X0 to 41 |
| 0x100004090 | BL to mylib::next.thunk at 0x100004010 |
| 0x10000403c | ADDS X6, X6, #1 |
| 0x100004050 | RET X30 to 0x100004094 |

## What composes

The checker assembles temporary AnTT projects from the existing
[slide](../M7-path/slide.antt), [relocation](../M7-reloc-compose/Lib.antt),
[increment](../M7-mir-step/Lib.antt) and [control](../M7-steps/src/Lib.antt)
proofs. It checks them with one thread and no cache. The trace project
admits 74 declarations, including 11 from the packed MIR module, 12 from the increment module and 15 from
[the comparison model](../M7-flags/).

`verified-return` combines `nested` with the [packed MIR decoder](../M7-mir-step/Payload.antt).
The checker extracts the packed caller and callee by ItemId and name from
the supplied verdict. In AnTT the caller must decode to the call with 41
and the callee to strict byte addition by 1. The theorem equates the decoded
MIR result with the restored return value for the same state that returns
to the original LR with SP and FP preserved. Altering the argument or the
callee mode must invalidate this theorem even when the native words stay
unchanged. M7-path additionally checks the replay against the entire verdict.

`internal` obtains a control step from the observed backward BL word via
the BR26 patch formula. This internal branch is already resolved in the
object. The formula establishes the instruction's value without requiring
a relocation record for that site.

`composed` starts at the BL for a common nonnegative image slide with a
representable continuation and any input whose low byte is below 42.
The incoming SP must be 16-byte aligned, below 2^63, with at least
112 bytes above the stack limit in X27. The slot contents can be arbitrary.

* `layout` checks the 16-byte save area and 96-byte local allocation,
  with aligned, separate input and result slots. The compare operands
  are nonnegative signed values. The room bound establishes the B.GE
  success condition.
* `restore` follows X29 and X30 through stores at FP and FP+8, then
  reconstructs the registers from the updated word memory after both
  spills. It proves SP restoration and recovers the arithmetic result
  from FP−32. `outside` preserves aligned words outside the frame.
* The connected trace reaches the callee, takes the success path and
  returns via the reloaded X30. PC and X30 both equal the continuation.
  SP, FP and the stack limit are preserved. The result agrees with
  strict MIR byte addition. The fixture's 41 gives 42.

The artifact check compares all 15 caller and 17 callee words, including
both branches to `_overflow`, with the recorded encodings. `caller` decodes
the MOVZ immediate, invokes `composed` and proves that the result is 42.
The callee preserves aligned words above its frame. `nested` uses that
fact to recover the outer saved FP and LR and prove that the final RET
returns to the caller of app::main with SP and FP restored.
For nonnegative signed addresses and SP at least 112, `guard-fails`
covers insufficient space. `overflow-edge` proves that the branch reaches
the handler under image slide and preserves LR. The initial stack save
must be valid even on this edge. AnTT rejects seven altered models that misdecode the MOVZ immediate,
reload the outer LR from the FP slot, read
X30 from X29's slot, restore only eight bytes of SP, overwrite the
saved X30 with the result, shift the overflow destination by four bytes, or replace BRK with NOP.

`overflow-stop` combines the failed comparison, the branch destination
and the encoding of `BRK #0`. When supplied with the fixture, the checker
also builds a separate ARM64 probe from both matched functions and breakpoint
at the original relative distance. It sets X27 to simulate a stack limit
112 or 111 bytes below SP. The first child must return 42 and the second
must terminate with SIGTRAP. Entering app::main instead exercises both
frames. It returns 42 at 208 bytes, traps in the callee at 207 and traps
in the caller at 95. This tests the software limit, not a page fault.

## Proof boundary

The frame is a hand-written projection of this straight-line path.
The encoding proofs and artifact checks do not derive that projection
from a general ARM64 decoder. The model uses aligned word memory with
valid, private stack storage and no faults or interference. It summarizes
the successful control path by its offsets, derives B.GE from the
NZCV flags of CMP for nonnegative signed addresses and projects ADDS onto its destination. It omits
ADDS flag effects and Darwin exception delivery. MIR provenance, extraction, loading, execution after the
outer return and the correspondence to hardware remain trusted.
