# Scalar floating-point selection on Apple Silicon

Run `python3 -B check.py /path/to/rattle-aarch64-macos` with an experimental
native O3 compiler. Use `--control` with a compiler from before this change.
The script retains the build directory printed on the first line.

The [selector](../M6-native/scalar.rt) checks a complete instruction
sequence and its sole overflow relocation. It keeps the frame check,
arithmetic word and operand order. It removes the private stack traffic
in eight two-input leaves (add, subtract, multiply and divide at both
precisions). The two multi-operation expressions must fall back.

The control and experimental builds both run the application and link a
second executable to probe every leaf by its checked address. Twelve bit
patterns per operand cover signed zeros, subnormals, finite values,
infinities and quiet and signaling NaNs. The probe compares the returned
D0 bits with baseline for 1,440 calls per build. Replacing each addition
with subtraction must reproduce the subtraction results without changing
any other output.

On 22 December 2026 the control selected zero functions and 03105add8
selected eight. Both passed all comparisons. The [local proof](../M7-scalar/)
treats the ordered floating-point operation as opaque and assumes private,
accessible stack space. The test does not establish a general IEEE 754
model or cover all floating-point environments.
