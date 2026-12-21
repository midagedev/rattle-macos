# Experimental ARM64 selection inside the compiler

From the repository root, choose a fresh work directory and the native
bootstrap compiler. Use the same release cache as for other native builds.

```sh
port=rattle/tools/arm64-port
work=$(mktemp -d)
bash rattle/tools/release/build-native.sh --work "$work" --compiler "$STAGE1B" \
  --m6-native-arm64 --no-bundle
export RATTLE_BIN="$work/dist/rattle-aarch64-macos"
python3 -B "$port/M6-native/archive.py" "$work"
python3 -B "$port/M6-native/check.py"
python3 -B "$port/M6-mir/check.py"
```

The flag implies [M6-mir](../M6-mir/) and stages two additional crate
roots in the archive before source ID generation. The same graph drives
the bootstrap hash and selfbuild. The archive check recomputes the
source ID from the manifest and checks the generated constant, BUILDINFO
and binary. Pass a second path to an earlier MIR-only work directory to
compare codegen, compiler_source and rattle cache keys.

Only the copied archive changes. In this compiler,
`build --unproved --target aarch64-macos -O3 --whole-program --notes`
runs the M6-mir passes and builds baseline definitions first. Before the
Mach-O link, the experimental path matches named functions by item ID
against those definitions. Each candidate must have one or
two u32, u64, i32 or i64 parameters. Each must match the return type or
widen from i32 to i64 or from u32 to u64. This permits mixed widths in
the same signedness family. Other signatures use baseline. A successful lowering uses
the compiler's MIR-to-Mid translation, graph loader and constant evaluator,
the [selector](../M6-o3/) and the [X6 adapter](../M6-abi/). The adapter
keeps the original declaration, frame, overflow guard and relocation.
A declined candidate keeps its entire baseline body. The report counts
actual replacements. Both body generation passes cost time.

The fixture exercises arithmetic, comparisons, nested branches and a
back edge. A Rust oracle covers signed limits, bitwise NOT, arithmetic
right shift, byte swapping, zero counts and mixed register/literal forms.
The zero-count cases include zero, the high bit and asymmetric words. For i32 results the adapter
uses SXTW X6, W0 to preserve the internal sign-extended representation.
The caller widens each i32 result to i64 before comparing it with rustc.
Because this also extends the sign at the caller, a separate check
removes the redundant extension after each call to `invert_signed` in a
disposable object. The raw X6 result must still agree. Replacing the
signed return with MOV W6, W0 must then fail specifically at i32::MAX.
Division, a signedness change, three arguments and population count
exercise fallback. The test checks
the ARM64 object, the number of selected bodies and their X6 exits,
links each mode with Darwin shims and compares exit code and both streams.

This experiment depends on the M6-mir command gates. It adds no proof,
no separate compilation and no general register allocator. It assumes
the internal calling convention, the graph loader's zeroed scratch
invariant and compatible bootstrap, image and shim inputs.
