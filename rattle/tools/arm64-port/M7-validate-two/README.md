# Calling the same strict u8 leaf twice

This checks the baseline machine path for the [two-call fixture](../M7-two-calls/entry/src/main.rt).
The first result becomes the next argument. The two calls share the same
callee and reuse the same stack, with distinct link addresses. Neither
invocation starts from a fresh memory image.

```sh
tmp=$(mktemp -d)
export RATTLE_PROVE_ARGS="--threads 2"
bash ../../rattle-mac/build.sh ../M7-two-calls/entry.crates --prove -o "$tmp/entry"
ANTT=/path/to/antt nice -n 10 python3 -B verify.py "$tmp/entry" --negative --native
```

For an existing trusted build, pass its signed executable with its adjacent
`.build/prove` folder. The optional native replay uses Apple Silicon and
Clang. The generic proof alone requires only the checkout and AnTT.

```sh
antt check --no-cache -j 1 src/Lib.antt
```

## Claims and assumptions

* [ValidateTwo](src/Lib.antt) accepts a 19-word caller. Both BL offsets
  must resolve to the same supplied PC. It checks PC+36 and PC+52 on the
  two returns. The first result is narrowed, stored at incoming SP−48 and
  reloaded into X0. The second is narrowed, stored at SP−40 and returned
  in X6. For the fixture X0 ends at 41 and X6 at 42.
* The proof reuses [ValidateLeaf](../M7-validate-leaf/src/Lib.antt) for
  the 17-word add/subtract body and its guard. `SafeTwice` requires strict
  arithmetic to be defined on both arguments. Incoming SP must be below
  2^63. The caller needs 112 bytes and the combined path needs 224.
  With X27 fixed, if the first leaf passed its guard the second will pass
  it too. `secondGuard` proves this directly from the transferred state.
* Shortages before the first BL and after it reach the same checked BRK
  when the indicated stack saves can run. The corresponding address
  arithmetic assumes SP of at least 112 and 224 respectively and a limit
  no higher than the prior SP. No exception handler is modeled.
* On a normal return `validateMemory` relates aligned 64-bit cell reads to
  little-endian bytes at four successive snapshots. It requires valid
  input bytes, aligned SP and 64-bit incoming FP and LR. Bytes outside
  [SP−160, SP) are unchanged. The two 112-byte child allocations never
  coexist. X27 is the fixed limit parameter, not writable memory.
* [FetchTwo](FetchTwo.antt) composes both calls with the checked image
  fetch at every aligned, non-overflowing text slide. The fixture driver
  checks the named entry, leaf MIR and named leaf, mappings, trap, concrete
  values and both safety conditions. It does not parse the two-call MIR
  entry or validate the Darwin helper. Those joins belong to the program
  validator.
* Native replay relocates the checked caller, callee and trap by a common
  delta. It substitutes a recorder branch for BRK and observes X0, X6,
  LR, SP, FP, GE and X27 with 0, 111, 112, 223, 224, 225 and 4096 bytes
  available. The separate signed execution is uninstrumented.
