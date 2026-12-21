# Replace a closed integer leaf in a retained MIR unit

Run `RATTLE_BIN=/path/to/rattle python3 -B leaf_patch.py` on Apple Silicon.
The input is the [30-function O3 fixture](../M6-o3/source.rt). The driver
asks the compiler to lower only the edited definitions, matches IDs and
labels, retains the other packed bodies, rebuilds the unit envelope and
compares every byte with a fresh full compilation. It checks one larger
body, a second edit, a no-op and a two-body rollback. The clean build
is a test oracle. Repacking still visits the entire unit.

[The O3 harness](../M6-o3/check.py) uses the same operation for XOR to
OR and back. It rewrites only combine.packed and requires the changed
program to fail its old oracle. After rollback both linkers run all cases.

Only two known public leaves with fixed signatures and a restricted
bitwise grammar are eligible. This assumes the same compiler, source
context and target throughout one process. No persistent cache is read.
The fixture has no dependencies on either body. Signature changes,
calls, attributes and arithmetic outside this grammar fail closed.
General code needs the driver's dependency tracking. The experiment
does not reuse proof verdicts or skip downstream object generation.
