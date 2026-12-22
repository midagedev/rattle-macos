# Two-literal calls to u8 AND, XOR and OR

On Apple Silicon with the native compiler and AnTT configured, run

```sh
tmp=$(mktemp -d)
python3 -B call_logical.py "$tmp" --generate
export RATTLE_PROVE_ARGS="--threads 2"
bash ../../rattle-mac/build.sh "$tmp/xor.crates" --prove -o "$tmp/xor/p"
python3 -B call_logical.py "$tmp" --native
```

The signed entry calls `logical::xor8(213, 118)` and exits with 163.
To exercise both other encodings with the existing twelve-leaf fixture,
use that fixture's signed executable as `--leaves`, or build it once with

```sh
bash ../../rattle-mac/build.sh "$tmp/crates" --prove -o "$tmp/p"
python3 -B call_logical.py "$tmp" --native --leaves "$tmp/p"
```

The optional controls keep the linked AND and OR leaves intact. They
relink a copy of the XOR caller in memory with new guard and BL distances
and new literals for `255 & 0` and `85 | 170`. These two callers are synthetic.
The native probe places a register recorder at the trap destination and
replays each pair with 0, 95, 96, 207, 208, 209 and 4096 bytes above X27.
The signed XOR program runs separately without instrumentation.

## Proof scope

`CallerLogical` derives the returning step count from the input words.
Tag 0 uses 21 words (ANDS), and tags 1 and 2 use 22 (EOR or ORR followed
by a test). The proof connects each accepted body to the shared
`CallerValue` return and byte-memory theorems. It proves the child guard
agrees with the two-argument arithmetic guard on the caller's outgoing
state. The caller reserves 96 bytes and the leaf reserves another 112.
The normal path preserves SP, FP and LR, returns the value in X6 and
leaves X17 equal to the second argument. Byte preservation outside the
written stack range requires aligned SP, valid incoming bytes and
64-bit FP and LR. The guard model assumes stack headroom for saves
before each check and signed-safe address comparisons.

Stage `FetchLogical.antt` after FetchSlide and FetchPair in the image
validator to apply these conclusions to slid mapped words. The local
harness uses Python for symbol extraction. It tests the supplied words
and both trap targets, leaving image mapping, symbol resolution and the
MIR connection to the integrated validator. Neither test models the
operating system's handling of BRK.
