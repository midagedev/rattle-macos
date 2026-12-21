# Local ARM64 selection in the 17-crate assembler

The native O3 experiment can optimize parts of functions that the
whole-function selector declines. The two counts are reported separately.
In the unmodified assembler, three of 127 bodies used whole-function
selection. Another 84 contained local changes, including 17 in
`assembler` and both in `arm64_encode`.

* In 44 of those 84, [pairing](../M6-native/pairs.rt) combines the first
  two argument spills. Two NOPs keep every subsequent address fixed.
* In all 84, [forwarding](../M6-native/forward.rt) replaces a redundant
  LDUR immediately after STUR with a register move or NOP. There were
  1,032 sites. The store remains in place. The pass restricts access to
  eight-byte aligned slots in the private frame, excludes direct branch
  targets and relocation overlaps, and declines indirect dispatch.

The comparison uses the same sources and the same whole-program O3
pipeline. The control compiler predates the local rewrites. Set
`RATTLE_BIN` to the experimental compiler, `OLD` to the control and
`ANTT` to the native checker. Run from the port directory.

```sh
python3 -B M6-forward/check.py
python3 -B M6-pairs/check.py
python3 -B M5-quick/compare-std.py "$RATTLE_BIN" --native-o3
# Use the directory printed by compare-std as DIR.
python3 -B M6-forward/control.py "$OLD" "$DIR"
python3 -B M6-pairs/artifact.py "$DIR"
python3 -B M7-forward/check.py --assembler "$DIR"
python3 -B M6-forward/runtime.py "$DIR"
```

The [forwarding checker](../M7-forward/) compares the old and new object
text, the linked executable and the compiler's trace. CPU state equivalence
requires entry through the store and private, accessible memory. The
compiler assumes that the baseline code preserves X29 and that no outside
code enters at a private instruction. These are static counts. A site in
a cold function can have no effect on elapsed time.

## Execution on one M3 Pro

With the compiler build finished, 24 measured runs per program gave
median whole-process times of 922.6 ms for baseline, 79.0 ms for the
previous O3 and 84.5 ms for O3 with local rewrites. The median of the
within-round ratios was 0.088 against baseline and 1.000 against the
previous O3. Ratios are paired before taking the median, so they need
not equal ratios of the medians. The harness cycles through all six
orders and discards the first cycle. Every run includes process startup
and checks the exit status and output.

These results concern the compact assembler fixture on one machine with
normal background activity. Baseline and O3 differ in whole-program
optimization, inlining and generated runtime code. Both O3 versions
were faster on this fixture. The paired timings do not establish a
separate speedup from local forwarding or paired spills. The Apple-linked
O3 text was 718,608 bytes against 354,288 bytes for baseline.

For a retained comparison, run
`python3 -B M6-forward/check.py --assembler "$DIR"` to replay the current
pairing and forwarding code on the original function bodies without
rebuilding the compiler. This requires the two unstripped objects
`old.o` and `native.o`. The probe reconstructs the overflow relocation
on resolved instructions. It does not recreate the other pre-link
relocations. It excludes separate indexed rewrites by exact byte pattern.
On compare56 it reproduced all 84 affected functions byte for byte.
The standalone probe also exercises 10,368 slot/register combinations and
31 negative controls, including the [shared body guards](../M6-pairs/README.md).
