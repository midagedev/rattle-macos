# Validate the ARM64 field packing rewrite

The opt-in O3 [field selector](../M6-native/fields.rt) recognizes two
masked inputs and an OR with a constant. One input contributes its low
five bits shifted left by five. The other contributes four or five bits.
A single BFI can place the first field above the second.

[Lib.antt](src/Lib.antt) proves equality for both input orders, both
field widths, arbitrary register values and every pair of 16-bit constant
halves. The instruction model includes the BFI decoder and preserves
registers above X11 except scratch register X16. The result in X0 also
agrees after the native adapter copies it into X6. The sequence uses no
flag-setting instructions.

Run from the inner `rattle` directory with rustc, Xcode Command Line Tools
and a native AnTT checker on Apple Silicon.

```sh
port=tools/arm64-port
python3 -B "$port/M7-field-pack/check.py"
```

This compiles the selector and encoder sources via rustc, checks 24 exact
before/after instruction lists with AnTT, executes 49,152 calls on the
CPU, then requires rejection of 482 nonmatches by the selector and 48
altered encodings by AnTT.

## Compare compiler outputs

Use two native compiler builds, one before and one after the field pass,
and the [AST probe](../M6-lookup/) built from the same checkout. The
directories must be new.

```sh
RATTLE_BIN="$OLD" python3 -B "$port/M6-lookup/fields.py" "$PROBE" --native --work "$work/before"
RATTLE_BIN="$NEW" python3 -B "$port/M6-lookup/fields.py" "$PROBE" --require-fold --work "$work/after"
python3 -B "$port/M7-field-pack/check.py" --before "$work/before" --after "$work/after"
```

On 22 December 2026 the three extracted assembler functions `rmif`,
`sign_lanes` and `spread_lane` each went from 27 to 17 words, including
their frames and returns. The 55-word three-input control stayed unchanged
apart from its guard displacement. The two programs used the same sources
and MIR payload, with different compiler version headers. Each call site
in the comparison used the same inputs. The combined check admitted 119
declarations without holes and rejected 66 modified instruction lists,
including changes to the branch to the overflow handler and to the return
register.

Python checks the source and MIR files and extracts the words from both
objects and both signed executables with the section reader, `otool` and
`nm`. AnTT checks the complete adapted lists including guard targets and
the BRK word. The semantic equality is for the register computation and
result adapter. It assumes the original code matches the source and the
surrounding frame, stack check and return implement the native convention.
This check does not establish a general O3 compiler theorem or a speedup.
