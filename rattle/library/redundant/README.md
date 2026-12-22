<!-- SPDX-License-Identifier: Apache-2.0 -->
# redundant

Runs a computation two or three times and compares the results, to notice a flipped bit. It needs only `core`.

```rattle
use redundant::{ResultMismatch, three, two};

fn checksum(words: [u64; 4]) -> Result<u64, ResultMismatch> {
    two(move || words[0] ^ words[1] ^ words[2] ^ words[3])
}
```

| Function | What it does |
|---|---|
| `two(f)` | Runs `f` twice. Different results are `Err(ResultMismatch)`. |
| `three(f)` | Runs `f` three times, and gives what at least two runs agree on. Three different results are an error. |
| `three_reporting(f)` | The same, with the number of the run that was outvoted, from 1 to 3. |
| `agree(a, b)`, `majority(a, b, c)` | Only the comparison, for runs of your own, such as on several threads. |

- **Each run gets its own copy of what `f` captured.** So `f` has to be `Copy` and `'static`: capture numbers and arrays with `move`. A closure that borrows doesn't compile. All copies are made before the first run.
- **The result needs `Eq`,** which floats don't have, since a NaN isn't equal to itself. Give their `to_bits()`.
- **The runs follow each other on one thread.** `two` takes about twice the time of `f`, and `three` about three times.
- **A wrong result that is outvoted may be the first sign of bad memory.** Log what `three_reporting` tells.

## What it doesn't notice

- A flip before the copies are made. All runs then get the same wrong input.
- A flip in the comparison, or in the result after it.
- A flip in the program's code, in a constant or a static, or in memory that `f` reaches by a `&'static` or a raw pointer. All runs use the same one.
- The same wrong result twice. A broken processor may give it each time.
- A flip that crashes the program, or makes a run go on forever.
- A mistake in `f`.

`f` should give the same result each time and have no other effect. Its I/O happens once in each run, and so do its changes to a static.

This makes some errors visible. It doesn't make a program safe against bit flips, and nobody has measured what share it finds.

## What is proved

- `two` and `three` give only a result that `f` can give. If they give an error, two runs of `f` had different results, so an `f` with one possible result never gets one.
- `majority` gives what two of the three agree on, and names the third.
- They are total if `f` is.

The proofs assume that memory keeps its values, as every proof here does. So they don't say that a flip is noticed. A contract can't say how many times `f` ran either. The tests in `tests/flips` flip bits of the copies and the results, and count the runs.

## Why the runs aren't merged

An optimizer may do equal work once, and then compare the result with itself. Two things prevent that:

- **Each run is a call of one function that is never inlined,** and has a `black_box` around its input and its result. A `black_box` counts as an effect, so each call has to stay, even if `f` captured nothing.
- **Each copy goes through a `black_box` of its own,** so the optimizer can't tell that they are equal.

No proof covers this. It depends on how each code generator treats `black_box`. `tests/rattle-mac/redundant.sh` counts the calls in the machine code of `tests/merging`, with the quick arm64 backend and with LLVM at `-O3`. The x86-64 backend's `-O3` passes the value to an unknown call, which should do the same, but that isn't tested.

What the compiler computes at build time, such as a `const`, is computed once.
