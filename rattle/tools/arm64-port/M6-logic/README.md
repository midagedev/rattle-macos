# Native ARM64 O3 logical immediates

Run `python3 -B masks.py OLD_COMPILER NEW_COMPILER` on Apple Silicon,
using experimental native O3 builds from immediately before and after
the logical-immediate change. Both builds need the native selection trace.

The fixture tests AND, OR and XOR on u32 and u64 with each literal on
both sides of the operator. It compares the previous and new O3 code
for each selected leaf. The 12 uses of 0xfff should replace a move and
register operation with one logical immediate. The 12 uses of 0x1234
should keep identical register code. Each executable also checks 120
values against the host reference, including zero and unsigned maxima.

See [the Mid tests](../M6-o3/) for wider mask coverage and
[logical instruction checks](../M7-logic-imm/) for the model assumptions.
