# M7.3 · Baseline allocation from Mach-O instructions

On Apple Silicon set `ANTT` to the checker and run from here

    python3 -B check.py /path/to/linked.o /path/to/p

Use the [M7-path](../M7-path/) fixture before its temporary files are
removed. Both the linked object and unstripped executable must yield the
same three allocation phases. Without arguments only the three recorded
instruction triples are checked.

The extractor pins the surrounding code, including the X29/X30 pair and
the X6 consumers. It sends the actual SUB, STUR and LDUR words to AnTT.
The predicate checks the frame adjustment, base register, access size,
negative displacement, local bounds and matching reload. The two X6
values in `mylib::next` have separate lifetimes at FP−24 and FP−32. The
caller spills X6 at FP−24. Each phase includes the FP/LR slots so a
collision with either is excluded.

For every accepted triple and valid incoming SP, `actual_slot` connects
the computed slot to the FP-relative byte address. `allocation` applies
the [plan soundness theorem](../M7-plan-check/) to the saved scalar.
The generated `bytes` theorems instantiate the little-endian memory effects
at each extracted pair. They show that the actual LDUR displacement recovers
the stored 64-bit value and that every byte outside its eight-byte slot is
unchanged, including the saved FP and LR. The callee theorem composes
both stores in execution order and recovers both words after the second
store for arbitrary input and result values.

The [liveness checker](liveness.py) follows ten ordered scalar transfers
from the argument in X0 through the callee's MOV, UBFX, spills, reloads
and ADDS, then through the caller's UBFX and final spill pair. The extractor
pins the surrounding instructions and checks the store before each reload.
The model names stack words by depth below the outer incoming SP. For
each transfer, `step` proves that agreement on live inputs implies agreement
on live outputs for any deterministic unary value operation. Composing
these steps proves that equal initial X0 values suffice for equal final X6
values. It checks the expected live location at every boundary and permits
an arbitrary X6 clobber between each store and reload.

Each stack tag equals 32 plus the physical byte depth, reserving tags 0–31
for registers. The extracted caller consumes 96 bytes and the callee 112.
Given a 16-byte aligned incoming SP, room for both frames and successful
guards, `physical` relates each tag to its byte address. The generated
`nested` theorem places the callee below the caller's allocated frame.
Both callee spills preserve every caller byte. After the caller writes its
result, all three projected words remain distinct and readable in the
model, and the caller's saved FP and LR are unchanged. Reading a popped
frame is a property of the byte map, not permission for the caller to
dereference released storage.

The [frame checker](frames.py) passes six ordered instruction words
from each thunk to AnTT. It checks STP/LDP register pairs, addressing modes
and offsets, MOV aliases and the SUB operand. The projected SP semantics
use the scaled pair offsets and the 12-bit arithmetic immediates. The
`unwind` theorem connects both decoded depths to the separation theorem's
frame sizes. It includes the child's FP/LR save and both scalar stores,
preserves caller bytes, recovers the parent FP from byte memory and proves
the child's and parent's SP return to their respective incoming values.

The generated `recover_link` theorem follows X30 through the child STP,
the two scalar spills and the reload from FP+8. For each supplied text base,
`return_to_caller` uses the extracted BL and RET words and the
[control semantics](../M7-steps/) to prove the branch enters the child,
the reload recovers the actual PC+4, and RET resumes at this continuation.
The theorem allows any common nonnegative image slide with a representable
continuation. It assumes execution reaches the matched RET at child+64.
The final check needs the [bootstrap mounts](../M7-branches/).

Twenty-three mutations cover recovering FP as LR, losing the link address,
replacing RET with NOP, incorrect STP and LDP scaling, restoring LR as FP,
a changed caller push, lost frame depth, using the caller SP in the callee,
a caller store into released storage, a swapped store and reload, clobbers of X0,
the input slot, the ADDS operand and the return value, plus frame alignment, FP alias, out-of-frame access,
a different reload address, the wrong value register, a short store,
overwriting the input and aliasing two otherwise valid slots.

This validates the projected memory effects. The proof assumes
valid private stack memory, a successful guard, correct extraction and the
modeled effects of these encodings. The liveness transfer abstracts away control,
addresses, flags and exceptions. The SP proof uses the selected encodings and assumes the modeled transfers execute without interruption.
The model does not derive live ranges across arbitrary branches, model
the chronology of all FP/LR operations or verify the general allocator.
