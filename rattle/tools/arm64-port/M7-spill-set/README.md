# M7.3 · Finite spill plans

Run `ANTT=/absolute/path/to/antt python3 -B check.py` here. Five negative
checks introduce slot aliasing, repeated registers, an out-of-frame index,
a lost store value and a reload from the first slot.

A plan enumerates a finite subset of X0 through X30 and assigns distinct
eight-byte slots in any order. It must supply pairwise distinct register
and slot indices, frame bounds, a 16-byte aligned 64-bit SP and room for
all frame blocks. The example maps X19 through X21 to slots 3, 2, 1.

By induction on the length of each prefix, the [byte model](../M7-memory/)
and [slot definitions](../M7-slots/) establish the following.

* Every slot is aligned and inside the frame. No write changes bytes
  outside the frame.
* Subsequent stores leave each saved value intact. After arbitrary register
  changes, reloading the complete plan recovers every selected 64-bit value.
* Registers absent from the plan keep their values from just before reload.

The model requires the same plan and saved memory at reload, sequential
fault-free accesses to private stack storage and a stable addressing base.
The actual register allocator must supply a valid plan. Emitted machine
instructions, ABI register restrictions, SIMD and live-range analysis
remain separate obligations.
