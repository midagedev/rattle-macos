# ARM64 as a target of the original's O3 passes

The original's passes over Mid and Low are generic. This experiment gives them a
small ARM64 target, to see whether the passes **and their proofs** can be used as
they are. They can, from selection to the check of the allocation. No file of the
original is changed.

    RATTLE_BIN=... python3 -B run.py
    RATTLE_BIN=... RATTLE_PROVE_CACHE=... python3 -B check.py --mutations [--upstream] [WORK]

`run.py` builds the passes for macOS, compiles 14 functions with them, and
compares each with C in 20,000 calls. `check.py` checks the theorems of the two
crates and refuses ten changed copies. With `--upstream` it also checks the
theorems of the original's passes that `run.py` uses: `select_base`, `register_alloc`,
`check_alloc`, `tails`, `share` and `block_order`. The cache is one of
`tools/prove/rattle-prove`.

| Folder | What it holds |
| --- | --- |
| `target/` | `Machine`, `Odds` and `Paired`: seven operations, ten conditions, their meaning |
| `select/` | `Forms`, `Chip`, `Halves`, `Joins` and `Selects` |
| `demo/` | functions of Mid written by hand, and an emitter of words that **nothing proves** |

**Covered:** moves, constants, `+`, `-`, comparisons and branches on integers of 32 and
64 bits, and words of a call in general registers. Selection refuses every other line, so
such a function would go to another backend.

**What the theorems give.** `select_base::select::<Rules>` returns `Ok` only for Low that
refines the Mid it was given. `share::share_and_check::<A64>` returns `Ok` only for an
allocation that refines the Low before it. Both statements are the original's, for the
meaning in `target/specs/Meaning.antt`.

**What they don't give:**

- That the meaning is what an ARM64 processor does with the emitted words. That takes a
  proved layout and emitter, which the original has for x86 alone.
- Rattle's own convention. The demo passes arguments in X0 and X1 and keeps X19 to X28, as
  C does. The original's lowering numbers its places by x86's registers.
- Calls. Low can say them, but no rule or demo here makes one.
- Anything of the order of the blocks. It is a search, and the layout has to check it.
