# M7.7 · From a Clang BIC hint to a packed Rattle leaf

Run `ANTT=/path/to/antt RATTLE_BIN=/path/to/rattle python3 -B check.py`
on Apple Silicon with Clang and nm. Add `--mir /path/to/original.mir`
to require a unique `source::changed` function with the same ItemId and
all 60 packed bytes. The supplied function then serves as the u64 proof
witness. No existing artifacts are modified.

The [Clang hint](../M6-lookup/clang_hints.py) uses unsigned 32-bit C.
The corresponding [Rattle source](../M6-lookup/source.rt) uses u64.
The checker generates the other width of each fixture in a temporary
directory and inspects both ARM64 object symbols.

| Type | Source | Clang word | Instruction |
| --- | --- | --- | --- |
| u32 | `x & (x ^ y)` | `0x0A210000` | `bic w0, w0, w1` |
| u64 | `x & (x ^ y)` | `0x8A210000` | `bic x0, x0, x1` |

[Lib.antt](src/Lib.antt) proves the bit identity
`x & (x ^ y) = x & !y` for any width containing x. It evaluates the
typed Rattle function with the upstream `run_function` semantics using
the [absorption helpers](../M7-absorb/). The proof checks both assignments,
the operand types and the returned local. The generated witnesses require
the exact packed bytes and the corresponding typed tree, including unused
local types. They check the instruction class, width, inversion, shift,
source and destination fields and following RET.

For arbitrary input registers the result in X0 equals the function value
on the low input lanes. A W write clears the upper bits. All other general
registers are preserved by the modeled BIC. Fourteen changes per width
must fail, covering the packed function, typed expression and both words.

## Rattle entry and return

Pass `--object /path/to/native.o` to check the 13 words at each of
`app::changed32` and `app::changed` plus the trap at `_overflow` in a
thin ARM64 Mach-O object with zero-based text and resolved local branches.
Without this argument the adapter uses explicit reference words.

The `bridge` theorem reuses the [stack guard](../M7-absorb/src/Entry.antt)
and checks both paths under a common slide. The prologue saves FP and LR
before checking for 64 bytes of room above X27. The failure path targets
the overflow trap. On success, BIC feeds a branch to the X0-to-X6 move.
X6 equals the return value of both the original function and the compact
two-local MIR with temporaries assigned in the opposite order. The proof
restores SP, FP and LR, returns to the incoming LR and preserves X1–X28
except X6. Eleven adapter changes per width and two compact MIR changes
bring the negative tests to 52.

The model assumes aligned, nonwrapping code, an aligned low-half SP,
a low-half stack limit, writable space for the initial 16-byte save and
readable saved bytes. Python selects symbols, extracts words and maps the
round-tripped packed fixture to a typed tree. These steps and the modeled
instruction semantics remain trusted. The compact form is a typed model,
not an extraction from the optimizer. The proof does not validate linking,
loading, return-target executability, NZCV preservation or selector behavior
on other functions.
