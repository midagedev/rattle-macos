# Experimental ARM64 selection inside the compiler

Use a completed [M6-mir](../M6-mir/) work directory built with the same
bootstrap compiler and cache. Keep its archive, output objects and cached
image. Choose a fresh destination on the same machine. The build reuses
the selfbuild store, so give it exclusive use of the cache while building.

```sh
port=rattle/tools/arm64-port
python3 "$port/M6-native/build.py" "$work" "$work-native" "$cache" "$STAGE1B"
export RATTLE_BIN="$work-native/rattle"
python3 -B "$port/M6-native/check.py"
python3 -B "$port/M6-mir/check.py"
```

Only the copied archive changes. In this compiler,
`build --unproved --target aarch64-macos -O3 --whole-program --notes`
runs the M6-mir passes and builds baseline definitions first. Before the
Mach-O link, the experimental path matches named functions by item ID
against those definitions. Each candidate must have two homogeneous u32
or u64 parameters and the same return type. A successful lowering uses
the compiler's MIR-to-Mid translation, graph loader and constant evaluator,
the [selector](../M6-o3/) and the [X6 adapter](../M6-abi/). The adapter
keeps the original declaration, frame, overflow guard and relocation.
A declined candidate keeps its entire baseline body. The report counts
actual replacements. Both body generation passes cost time.

The fixture exercises arithmetic, comparisons, nested branches and a
back edge. It also includes division to exercise fallback. The test checks
the ARM64 object, the number of selected bodies and their X6 exits,
links each mode with Darwin shims and compares exit code and both streams.

This experiment depends on the M6-mir command gates. It adds no proof,
no separate compilation and no general register allocator. It assumes
the internal calling convention, the graph loader's zeroed scratch
invariant and compatible bootstrap, image and shim inputs. The archive
inherits M6-mir's generated source ID. Keep the binary local and use a
fresh program cache. It is unsuitable for distribution.
