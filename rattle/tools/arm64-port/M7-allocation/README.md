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

Eight mutations cover frame alignment, FP alias, out-of-frame access,
a different reload address, the wrong value register, a short store,
overwriting the input and aliasing two otherwise valid slots.

This validates the projected memory effects. The proof assumes
valid private stack memory, a successful guard, correct extraction and the
modeled effects of these encodings. It does not derive live ranges, model
the chronology of all FP/LR operations or verify the general allocator.
