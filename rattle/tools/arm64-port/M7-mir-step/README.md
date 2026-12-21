# M7.2 · A strict byte addition in the native baseline

Run `ANTT=/absolute/path/to/antt python3 -B check.py` with the generated
mounts described in [M7-branches](../M7-branches/). This checks the recorded
instruction fixture with one thread, no cache, and no compiler rebuild.
AnTT admits 24 declarations, including 12 in the payload check. Changing the immediate from 1 to 2 must
fail the encoding proof.

For an existing [M7-path](../M7-path/) build, supply the four artifacts
while the work tree, all nine sibling MIR files, the verdict's
`objects.tsv` and its referenced compiler objects are available. Use a
trusted work tree and cache. The path runner normally removes temporary
files on exit. The checker reads these files without executing them.

```sh
python3 -B check.py --artifacts "$work/mylib.mir" "$work/p.build/prove/p.mir" \
    "$work/linked.o" "$work/p"
```

## Evidence

* For every byte literal `k`, `byte-word` proves the unshifted encoding of
  `ADDS X6, X6, #k`. The test also compares all 256 words with Apple clang.
  `byte-add` relates the decoded destination to strict MIR when the sum fits.
  `byte-overflow` proves that MIR rejects sums above 255. This leaves the
  runtime overflow check to the caller. The native fixture uses only k = 1.

* The [library](../M4.3/crates/mylib/src/lib.rt) requires `n < 42` and
  returns `n + 1`. The recorded native call with input 41 returned 42.
* `checked-add` relates the actual [MIR strict integer operator](../../../logic/semantics/language/src/Operators.antt)
  for u8 and 1 to the projected 64-bit ADDS destination for every input
  below 255, assuming the word encodes `ADDS X6, X6, #1`. The projection
  extracts the word's imm12 and reduces the result modulo 2^64.
  `next` specializes that result to the low byte of X0 under the contract.
  `overflow` shows the boundary at 255, where strict MIR faults.
* `sequence` checks the ARM64 encoding of seven instructions starting
  at `mylib::next.thunk + 28` against the bootstrap encoder. They move
  the argument, extract the low byte, spill and reload the input at FP−24,
  add 1, and spill and reload the result at FP−32. The artifact check
  matched all 28 bytes in both the object and signed executable.

## Verdict and replay boundary

[The reader](boundary.py) consumes the two formats independently. The
[verdict writer](../../../compiler/cli/rattle/src/proved.rt) serializes a
[whole-program MirFile](../../../compiler/cli/src/mir_file.rt), including
limits, entry ID, units and a rope of optimizer hints. The interpreter
instead takes per-crate files containing the compiler header, versions,
limits, a [Unit](../../../compiler/backend/codegen/src/unit.rt) and foreign
names. This fixture expects empty versions, hints and foreign names.
Checksums follow [Rattle's file checksum](../../../compiler/encoding/src/checksum.rt).
All replay files and baseline object headers must agree on compiler version.

The checker compares every verdict item by 64-bit ID, kind, full name and
exact packed payload. The captured example matched all 340 verdict items
against 28,616 replay items. It requires the reverse inclusion for app
and mylib, which together contributed seven items. The larger library
replay includes code outside the verdict. The checker derives the two
[ItemIds](../../../compiler/base/src/item.rt) from their qualified names,
requires the entry to be app::main and pins both records so that substituting
the same changed call in both files still fails.

[Negative tests](test_boundary.py) include recomputed checksums, duplicate
IDs, changed entry and target IDs, altered limits, invalid lengths and
trailing data. Checksums detect corruption. Authenticity of the original
verdict and the provenance of the recorded driver arguments remain trusted.

## From packed bytes to the byte-add theorem

The [fixture recognizer](Payload.antt) accepts the two particular packed
function layouts, following the [MIR grammar](../../../compiler/mir/specs/Internal/Grammar.antt).
It checks the complete prefix through each constant's type tag, reads the
eight-byte little-endian literal at byte 47 of the caller and 45 of the
callee, enforces the u8 bounds and matches the complete return suffix.
The prefixes include the call target and the callee's Binary, Add, Strict,
Int(U8) and Copy tags. Only the literals vary.

In artifact mode the proof input is both packed bodies extracted from
the verdict after the replay comparison. Without artifacts it uses the
two recorded bodies from the envelope tests. AnTT must decode 41 and 1
and apply `decoded-add` to the observed ADDS encoding. `decoded-overflow`
also bridges a sum above 255 to MIR rejection. These lemmas are conditional
on successful decoding and their stated arithmetic bounds. Five mutations
alter the target, argument, arithmetic mode and two bytes of the increment
inside the proof input, bypassing the preliminary checksum and digest tests.

## Remaining obligations

The recognizer specializes the layouts by inspection. Its agreement with
the full Rattle parser, the envelope extraction and the compiler input
still need proof. The logic
assumes the specified unshifted ADDS destination semantics and the input
in X6. It does not prove register allocation, the move, extraction, spill
memory, NZCV effects, instruction fetch, or any continuation. In particular
the result relies on valid stack slots and matching reloads. The artifact
check trusts the extractor, symbols and section layout. The linker and
runtime assumptions in M7-path still apply.
