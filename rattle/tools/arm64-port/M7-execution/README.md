# Following a native call one instruction at a time

Run the [native path check](../M7-path/) or, with its artifact directory
still available, run `ANTT=/path/to/antt python3 -B check.py DIRECTORY`.

The bridge uses the [MIR item matcher](../M7-mir-step/) and copies three
spans of the signed executable into the AnTT project as byte lists.
[Run.antt](Run.antt) fetches each word by the current PC. The trace is
determined by the bytes, including both conditional branches, BL and RET.
The input lists used as fuel contribute only their length.

With a 208-byte stack budget, 30 steps starting at `app::main.thunk`
return to the initial LR and restore SP, FP and LR. The `agreement`
theorem equates X6 with the strict u8 result decoded from the two verdict
functions. At 207 bytes the callee fails its guard. At 95 bytes the caller
fails its own guard. Both reach BRK. PC 1 denotes the modeled breakpoint
and PC 0 an unsupported instruction. Neither is a valid aligned code PC here.

The checker fixes layout, slide (zero) and entry SP (4096).
For every lower limit from 0 through 4096, the signed GE comparison proof
reduces the complete modeled state to one of three reference runs.

| Available bytes | Steps | Outcome | Theorem |
| --- | --- | --- | --- |
| 0–95 | 7 | Caller reaches BRK | `parent-short` |
| 96–207 | 15 | Child reaches BRK | `child-short` |
| 208–4096 | 30 | Return to the incoming LR | `enough` |

The model assumes successful access for the register saves before each
guard. A real unmapped guard page may fault before BRK.

For the successful path, `preserved` quantifies over the incoming frame
pointer, return address, argument, accumulator, GE flag and entire initial
word map. After 30 steps the PC equals the incoming return address, SP,
FP and LR are restored and the accumulator holds 42. The proof stops
before fetching any instruction at that return address.
Memory is an aligned word map. Only registers live on this path and the
observed GE condition are represented. ADDS sets GE for this positive sum.
The proof assumes the opcode interpretations, successful memory accesses,
private stack storage, correct extraction and unchanged text when loaded.
It excludes Darwin exception delivery and process startup. See the
[general slide and fetch checks](../M7-layout/) and [frame proofs](../M7-allocation/)
for related results under their own hypotheses.

## Stack writes

For every initial word map and every queried address, `footprint` gives the
final word at that address. With entry SP 4096 the caller saves FP and LR
at 4080 and 4088 before checking the limit. The child saves its pair at
3984 and 3992. The 95-byte and 207-byte budgets stop after the first and
second pair respectively. With 208 bytes the child also writes 41 and 42
at 3960 and 3952, then the parent writes 42 at 4056. All other words keep
their incoming values. This describes final memory in the word model.

One negative test moves both parent spill accesses from FP−24 to FP−32.
The result and restored registers agree, but the final word map differs.
