# M7.4 · 64-bit acquire/release compare-and-swap

Run `ANTT=/absolute/path/to/antt python3 -B check.py` on Apple Silicon
with Xcode Command Line Tools. This complements [byte CAS](../M7-atomic/).

The model reads a little-endian word from [byte memory](../M7-memory/).
Both outcomes return the previous word. A successful comparison replaces
exactly one word and preserves every byte outside it. A mismatch preserves
the entire abstract memory. The flag represents the comparison performed
after CASAL by the assembly probe.

The native probe checks the actual instruction word assembled by Clang
against the model's X16, X3 and X0 fields. It tests 216 combinations of
stored, expected and replacement values, including upper-bit differences,
and checks adjacent canaries, the old word, flag and final contents.
Four negative proofs change an ordering bit, the returned word, the store
width or the failure path.

Assume a single atomic transition, aligned writable normal memory with
eight valid bytes and no address wrap, 64-bit operands and ARM LSE.
The model leaves concurrent ordering, physical write-back on failure,
instruction decoding and correspondence to the compiler emitter open.

## Retry and ordering

`stable_retry` starts with a failed increment. A retry takes the returned
observation as its expectation and recomputes the wrapping replacement.
It succeeds if the word is unchanged, including the case where another
writer changed it and restored it. This is value equality, with no ABA
protection. `interference` allows a distinct intervening word. The second
miss preserves that value, and the third attempt succeeds in a stable
state. No progress is claimed under continuing interference.

The assembly retry loop checks the same CASAL encoding. Twelve native
increments exercise first-attempt and second-attempt success, including
unsigned wrap. Thirty additional runs insert a deterministic store between
operations and check the new value and exact retry count.

Two separate four-event models assume a strict visibility order and
the relevant reads-from edges. For a failed CAS reading a release
publication, an acquire bit orders the following payload read. A successful
release CAS orders a preceding payload store before the publication read
by an acquire consumer. With either bit cleared, the corresponding model
admits an explicit reversed payload order. These are implications of the
stated assumptions, without a general ARM memory model or hardware
concurrency proof. Four additional mutations lose the retry expectation,
drop the increment or clear one of the two ordering bits.
