# One proof for straight-line O3 leaves

`certify` in `src/Certify.antt` covers every leaf that consists of moves and
`&`, `|`, `^`, `+`, `-` and `*` on one of `u32` or `u64`, with at most six
arguments. It isn't a template per function. The checker decodes the emitted
words, executes them symbolically and compares the result with the MIR.
`complete` in `src/Frame.antt` adds the stack guard, the frame and the return.

Run it from `tools/arm64-port`:

    ANTT=... RATTLE_BIN=... python3 -B M7-straightline/check.py --all

It builds `leaves.rt` with native O3, compares calls with a reference on the
CPU, and asks AnTT for a certificate of each leaf. It then changes words of the
body, words of the frame and MIR operators. AnTT must refuse each change, or
the changed body must agree with the original on the CPU. `--mir` and
`--object` check another program instead of the fixture.

## What a certificate says

For every argument and every register file, if the strict arithmetic doesn't
overflow, `run_function` on the MIR returns the value that the decoded words
leave in X6. X18 to X28 keep their values. With enough stack the frame is
restored and the leaf returns to its caller. Otherwise it reaches the trap.

`u32` arithmetic that the selector emits as an X operation is accepted, because
a strict result fits in 32 bits.

## What it doesn't say

- Nothing about inputs where strict arithmetic overflows.
- Loads, stores, calls, branches, division, casts and shifts in the MIR aren't
  covered. Neither is an instruction outside `src/Decode.antt`, such as CMP.
- The decoder is this project's reading of the Arm manual. The model executes
  the words in order. It doesn't fetch them from the image.
- `check.py` extracts MIR and words. The linker, loader, signature and CPU are
  trusted. This doesn't prove the compiler or a whole program.
