# ARM64 as a target of the original's O3 passes

The original's passes over Mid and Low are generic. This experiment gives them a
small ARM64 target, to see whether the passes **and their proofs** can be used as
they are. They can, from selection to the check of the allocation. One thing of the
original is changed: the interface has a parameter for where the return address is.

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

They were vacuous at first: the premise `A64 linked` holds the original's copy, fill, compare
and remainder routines, and the decoder then had `InRange _ = ⊥` for the vector and float
forms that they use. It has these forms now, and `Witness.antt` proves that the premises can be met.

    ANTT=... python3 -B words/check.py --fresh --mutations [--demo WORK/demo] [WORK]

`words/src/Theorem.antt` is about `difference` (compare, branch, subtract, return) and
`sum_down` (a loop). Wherever a program has the function's bytes, they do what its checked
Low does. The Low and the words are those that `run.py` prints, and `--demo` compares them.

- What the words mean comes from the decoder of `M7-follows` alone, and what Low means from
  `target/specs/Meaning.antt`. `Numbers.antt` relates the two states.
- `IsEmitted` is the statement of the original's `Compiled.antt`, with ARM64's host for x86's.
  `Emitted` is the original's, unchanged. It wants the return address at SP, so the function
  ends with four words, as the baseline's do.
- `IsEmittedByLink` is the same statement with the interface's `Emitted` for a return address that is
  `linked`: it stays in X30 and the end is one `RET`. Until the interface had this parameter, it was a
  record of our own. `Same.antt` checks that x86's instance still computes to the original's text.
- `Answers.antt` runs the Low on four inputs, since `Emitted` asks nothing of Low that is stuck.
- `Program.antt` is a program with a function's bytes after those of the four routines, and proves
  `A64` and `IsLoaded` of it. `Witness.antt` has a processor that starts the function there,
  proves `IsAtEntry`, `IsSane` and that the rights can be granted, and states the four theorems
  for it with nothing left to assume. `Routines.antt` is made from the original's `o3_witness`.
- The witness's program has no tables, so what `A64` assumes of the table runtime holds without a
  routine for it (`Tableless.antt`). It shows that the premise can be met, **not** that a program
  with tables meets it: these routines need locked instructions, which are still `⊥` in the decoder.
- `Steps.antt` runs the decoder alone from the witness's start, on the inputs of `Answers.antt`. It gets
  the same answers and is back at the caller.
- `check.py` also has `grind` look for a contradiction in twelve premises. For `A64`, `Leaf`,
  `IsAtEntry` and `IsSane` the search is given up before its end. It is an alarm, and the witness is the proof.
- 28 changed copies are refused, and a comment in each of those files changes nothing, each in the declaration that `check.py` names. The two without some or
  all of the saved registers are among them. Before the witness the first of these was **not** refused.
- `Leaf.antt`, `Stacked.antt` and `Linked.antt` hold for any function without calls, area or
  arguments on the stack, if each of its lines is one that `Operations.antt` has.

**What is still open:**

- The emitter. The theorems are about the words of two functions, not about the code that
  gives them. `Operations.antt` has 64-bit constants below 65,536, sums and comparisons. It has no moves, no
  32-bit forms and no `Set`.
- Calls, spills and stack frames.
- Anything of the order of the blocks. It is a search, and the layout has to check it.
