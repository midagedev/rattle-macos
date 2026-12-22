# M6 on Apple Silicon

The [native O3 regression](../M6-native/#regression-checkpoint) compares
whole-program optimization and ARM64 emission with baseline. It uses a
different build flag from the original Quick experiment below. Both
routes remain opt-in.

## Quick product optimization

Build a separate compiler with `tools/release/build-native.sh --m6-arm64`
and its usual `--compiler` and `--work` arguments. This opts into the ARM64
Quick path and the product optimization. `BUILDINFO` records both switches.
The default and `--quick-arm64` alone stay unchanged.

Run from the inner `rattle/` directory on Apple Silicon with Xcode tools installed.

```sh
bin=/path/to/work/dist/rattle-aarch64-macos
tools/arm64-port/M6/check.sh "$bin"
python3 -B tools/arm64-port/M5-quick/compare-std.py "$bin" --require-quick
```

For a 32- or 64-bit register times a small immediate of the form
`1 + 2^k` or `1 - 2^k`, emit a shifted ADD or SUB. Both operands read the
same register before the destination is written. This handles aliasing.
A W operation clears the high half. Negative and positive factors have the
same low bits as ordinary wrapping multiplication at the selected width.
Signed 32-bit expressions sometimes reach this step widened to 64 bits.
The existing narrowing after such expressions still applies.

The test compares exit status and both output streams with baseline. It
checks overflow cases and disassembles the object to confirm the shifted
operands and an ordinary MUL for 23. On the first native build the body of
`add64` started with a single shifted ADD in place of two moves and a MUL.

This is an experimental optimization of unproved source builds. Full
`-O3` support and formal verification remain open. Use the test commands
above with the dedicated compiler to exercise this path.

## Folding 32-bit immediate offsets

The same opt-in mode handles Quick LEA with a 32-bit result, one general
register base and no index. A single ADD or SUB writing W keeps the low
32 bits and clears the high half without changing flags. This removes the
separate zero extension. SP and constants outside the immediate field keep
their original path. The check exercises +4095, −12288 (shifted by 12)
and +4097 (two instructions followed by narrowing), including wraparound.
