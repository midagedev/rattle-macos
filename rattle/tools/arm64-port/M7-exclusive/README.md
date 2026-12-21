# M7.4 · Exclusive loads and stores

On Apple Silicon with AnTT, a native Rattle compiler and Xcode command line tools:

```sh
set -e
work=$(mktemp -d)
RATTLE_BIN=/path/to/rattle bash ../../rattle-mac/build.sh crates --self-link -o "$work/probe"
"$work/probe"
ANTT=/path/to/antt python3 -B check.py
```

## Encoder and linked code

[main.rt](main.rt) calls the native
[load_exclusive and store_exclusive encoders](../../../compiler/backend/arm64/encode/src/memory.rt)
for sizes 1, 2, 4 and 8 bytes with both settings of acquire or release.
It compares 8,192 load words and 262,144 store words. This includes raw
field combinations with register overlap. Only the disjoint register
assignments used in the harness are executed.

[check.py](check.py) assembles, links and runs 16 increment loops and
16 CLREX controls. AnTT checks every linked word. Each loop uses X0 for
the address, W1 or X1 for the data, W2 for status and X3 to retain the
old value from the successful attempt. CBNZ W2 retries at the load.
[driver.c](driver.c) checks all of the following for every combination
of width and acquire/release bits.

* CLREX before the store produces status 1 and leaves memory intact.
* A maximum value wraps to zero and the next operation returns zero.
* Four pthreads issue 10,000 increments each. After joining, the final
  value and the multiset of all returned observations must match a
  sequential counter modulo its width. Across all configurations this
  checks 640,000 shared increments per run.
* Bytes above a narrow counter and both adjacent words keep their sentinels.

The harness cannot guarantee that any particular interleaving occurred.
CLREX exercises failure independently of scheduler timing.

## What the proof assumes

[Lib.antt](src/Lib.antt) models one naturally aligned address and one fixed
width in coherent, shareable normal memory. There are no faults, aliases
with different attributes or mixed-width accesses. The supplied memory
is a valid little-endian byte array. Each exclusive load samples the
location and an abstract, unbounded generation of its reservation granule.
An interfering write advances that generation, even if the bytes later
return to their old values. Unchanged generation implies unchanged loaded
data. Generations are a model of invalidation, not hardware registers.

The environment supplies the memory immediately before each store and can
refuse a valid attempt. A successful store requires a live local token,
the same generation and permission. It commits atomically and advances the
generation. The model consumes the token after each attempt. The loop
always takes a fresh reservation on retry. On failure the current memory
is preserved, which may already include another thread's changes.

Given those rules, AnTT proves status, width truncation, preservation
outside the written bytes, failure on invalidation or CLREX, and the
successful increment's relation to the current value. It checks two
competing reservations followed by a fresh retry and the case where
interfering writes restore the original data. Sixteen negative controls
challenge the model and the linked words.

The native encoder connection is exhaustive testing. The linked harness
uses Apple assembly and a local instruction interpretation. This result
does not prove a hardware monitor implementation, scheduling fairness,
eventual success, cross-location ordering or the full ARM memory model.
Acquire/release bits are checked in the encoding. The single-location
proof does not use them to infer publication of other data.
