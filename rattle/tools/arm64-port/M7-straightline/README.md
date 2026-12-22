# One proof for integer leaves

`certify` in `src/Whole.antt` covers every leaf on `bool`, `u8` to `u64`,
`i8` to `i64`, `usize` and `isize` that consists of moves, `!`, negation, `&`, `|`, `^`, `+`, `-`, `*`, `/`, `%`, shifts,
casts, comparisons, `if`, loops with `break` and `continue`, and returns, with at most six arguments. It
isn't a template per function. The checker decodes the emitted words and
executes them symbolically along every path. The result is a decision tree of
terms. The MIR gives another tree, and the two have to match. `complete` adds
the stack guard, the frame and the return.

Both trees stop at the head of each loop. There the certificate says which
registers and stack slots hold which locals, and the trees from that head have
to match too. `src/Cut.antt` proves that this is enough for any number of
iterations, also in nested loops. `heads.py` guesses the registers by running
both sides on a few numbers. Nothing trusts the guess: AnTT refuses a wrong one.

Run it from `tools/arm64-port`:

    ANTT=... RATTLE_BIN=... python3 -B M7-straightline/check.py --all
    ANTT=... RATTLE_BIN=... python3 -B M7-straightline/check.py --all --dev

It builds `leaves.rt`, `branches.rt`, `loops.rt`, `types.rt` and `signed.rt` with `-O3`, or with `--dev` without it,
compares calls with a reference on the CPU, and asks AnTT for a certificate of
each leaf. It then changes words of the body, words of the frame and MIR
statements. AnTT must refuse each change, or the changed body must agree with
the original on the CPU. `--mir` and `--object` check another program instead
of the fixtures.

## What a certificate says

Take any arguments, register file and memory. If the call returns within some
number of iterations, without overflow, a zero divisor or a shift that is too
long, `run_function` on the MIR returns the value that the decoded words leave
in the low bits of X6, as many as its type has. For a signed type those bits
are the number modulo a power of two (`src/Signed.antt`). The rest of X6 can be junk, and
so can the rest of each argument register. A Boolean's low byte has to be 0 or
1. A premise, `Wide`, says that the target's pointers have 64 bits, which gives
`usize` and `isize` their width. Rattle's semantics takes a silent step per iteration, and the theorem counts
them. X18 to X28 keep their values. With enough stack the frame is restored and
the leaf returns to its caller. Otherwise it reaches the trap. No byte outside
the frame changes.

A stack slot is 8 bytes at a multiple of 8 below X29. `src/Slots.antt` proves
that reading and writing those bytes is the same as using one register per
slot. A certificate can't depend on a slot that wasn't written.

`u32` arithmetic, logic and comparisons that the compiler emits on X registers
are accepted, because the numbers and each strict result fit in 32 bits.

Each certificate also evaluates one call, so its condition isn't empty.

## What it doesn't say

- Nothing about inputs where Rattle's semantics has no result, or where a loop
  never ends.
- Calls, pointers, floats and memory outside the frame
  aren't covered. Neither is an instruction outside
  `src/Decode.antt` and `src/Actions.antt`.
- CMP keeps its operands, also sign-extended, and CSET and B.cond compare
  them. [M7-flags](../M7-flags/) proves that the flags decide the same
  comparisons, for W and X registers and for CMN with a small number. That
  proof isn't composed with this one. Other instructions
  that set flags leave unknown flags, which no certificate can depend on.
- The decoder is this project's reading of the Arm manual. The model executes
  the words in order. It doesn't fetch them from the image.
- `check.py` extracts MIR and words. The linker, loader, signature and CPU are
  trusted. This doesn't prove the compiler or a whole program.
