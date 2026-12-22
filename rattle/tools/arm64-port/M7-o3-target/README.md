# ARM64 as a target of the original's O3 passes

The original's passes over Mid and Low are generic. This experiment gives them a
small ARM64 target, to see whether the passes **and their proofs** can be used as
they are. They can, from selection to the check of the allocation. No file of the
original is changed.

    RATTLE_BIN=... python3 -B run.py
    RATTLE_BIN=... RATTLE_PROVE_CACHE=... python3 -B check.py --mutations [--upstream] [WORK]

`run.py` builds the passes for macOS, compiles 14 functions with them, and
compares each with C in 20,000 calls, once for each way to return. `check.py` checks the theorems of the two
crates and refuses ten changed copies. With `--upstream` it also checks the
theorems of the original's passes that `run.py` uses: `select_base`, `register_alloc`,
`check_alloc`, `tails`, `share` and `block_order`. The cache is one of
`tools/prove/rattle-prove`.

| Folder | What it holds |
| --- | --- |
| `target/` | `Machine`, `Odds` and `Paired`: seven operations, ten conditions, their meaning |
| `select/` | `Forms`, `Chip`, `Halves`, `Joins` and `Selects` |
| `demo/` | functions of Mid written by hand, and an emitter of words that **nothing proves** |
| `words/` | proofs that two functions' words do what their Low does |

**Covered:** moves, constants, `+`, `-`, comparisons and branches on integers of 32 and
64 bits, and words of a call in general registers. Selection refuses every other line, so
such a function would go to another backend.

**What the theorems give.** `select_base::select::<Rules>` returns `Ok` only for Low that
refines the Mid it was given. `share::share_and_check::<A64>` returns `Ok` only for an
allocation that refines the Low before it. Both statements are the original's, for the
meaning in `target/specs/Meaning.antt`.

**Registers.** Low has the original's numbers, so `rdi` is 7 here too. The emitter maps each
to its X register, as the port's baseline compiler does, and 16 to 22 are X9 to X15.

## Two functions down to their bytes

**These theorems are vacuous as they stand.** Their premise `A64 linked` can't be true: it
has the original's copy, fill, compare and remainder routines, which use vector and float
forms that this version of the decoder has as `InRange _ = ⊥`. The check that was meant to
show it, a target without RBX among the saved registers, was not refused. So the theorems say nothing about
the bytes until a program that meets the premise is given.

    ANTT=... python3 -B words/check.py --fresh --mutations [--demo WORK/demo] [WORK]

`words/src/Theorem.antt` is about `difference` (compare, branch, subtract, return) and
`sum_down` (a loop). Wherever a program has the function's bytes, they do what its checked
Low does. The Low and the words are those that `run.py` prints, and `--demo` compares them.

- What the words mean comes from the decoder of `M7-follows` alone, and what Low means from
  `target/specs/Meaning.antt`. `Numbers.antt` relates the two states.
- `IsEmitted` is the statement of the original's `Compiled.antt`, with ARM64's host for x86's.
  `Emitted` is the original's, unchanged. It wants the return address at SP, so the function
  ends with four words, as the baseline's do.
- `IsEmittedByLink` is ours. The return address stays in X30 and the end is one `RET`.
- `Answers.antt` runs the Low on four inputs, since `Emitted` asks nothing of Low that is stuck.
- `Leaf.antt`, `Stacked.antt` and `Linked.antt` hold for any function without calls, area or
  arguments on the stack, if each of its lines is one that `Operations.antt` has.

**What is still open:**

- The emitter. The theorems are about the words of two functions, not about the code that
  gives them. `Operations.antt` has 64-bit constants below 65,536, sums and comparisons. It has no moves, no
  32-bit forms and no `Set`.
- Calls, spills and stack frames.
- Anything of the order of the blocks. It is a search, and the layout has to check it.
