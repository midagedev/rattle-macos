# One proof for integer leaves

`certify` in `src/Whole.antt` covers every leaf on one of `u32` or `u64` that
consists of moves, `&`, `|`, `^`, `+`, `-`, `*`, comparisons, `if` and
returns, with at most six arguments. It isn't a template per function. The
checker decodes the emitted words and executes them symbolically along every
path. The result is a decision tree of terms. The MIR gives another tree, and
the two have to match. `complete` adds the stack guard, the frame and the
return.

Run it from `tools/arm64-port`:

    ANTT=... RATTLE_BIN=... python3 -B M7-straightline/check.py --all
    ANTT=... RATTLE_BIN=... python3 -B M7-straightline/check.py --all --dev

It builds `leaves.rt` and `branches.rt` with `-O3`, or with `--dev` without it,
compares calls with a reference on the CPU, and asks AnTT for a certificate of
each leaf. It then changes words of the body, words of the frame and MIR
statements. AnTT must refuse each change, or the changed body must agree with
the original on the CPU. `--mir` and `--object` check another program instead
of the fixtures.

## What a certificate says

For every argument, register file and memory, if the strict arithmetic on the
path that is taken doesn't overflow, `run_function` on the MIR returns the
value that the decoded words leave in X6. X18 to X28 keep their values. With
enough stack the frame is restored and the leaf returns to its caller.
Otherwise it reaches the trap. No byte outside the frame changes.

A stack slot is 8 bytes at a multiple of 8 below X29. `src/Slots.antt` proves
that reading and writing those bytes is the same as using one register per
slot. A certificate can't depend on a slot that wasn't written.

`u32` arithmetic that the compiler emits as an X operation is accepted, because
a strict result fits in 32 bits.

## What it doesn't say

- Nothing about inputs where strict arithmetic overflows.
- Loops, calls, division, casts, shifts, Booleans as arguments or results and
  memory outside the frame aren't covered. Neither is an instruction outside
  `src/Decode.antt` and `src/Actions.antt`.
- CMP keeps its operands, and CSET and B.cond compare them. Other instructions
  that set flags leave unknown flags, which no certificate can depend on.
- The decoder is this project's reading of the Arm manual. The model executes
  the words in order. It doesn't fetch them from the image.
- `check.py` extracts MIR and words. The linker, loader, signature and CPU are
  trusted. This doesn't prove the compiler or a whole program.
