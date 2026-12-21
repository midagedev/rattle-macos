# Native ARM64 O3 implementation plan

## Current experiments

The [MIR compiler](../M6-mir/) feeds the baseline ARM64 generator after
whole-program optimization. The [native experiment](../M6-native/) adds
instruction selection inside the compiler. A 48-iteration program exercised
37 selected functions and four fallback leaves, including division.
The test checks direct calls, signed X6 returns and behavior against
baseline. It includes 241 checks against Rust, including width changes,
zero counts, population counts and byte swaps.
Both routes require an experimental build. The default guard still applies.

## Reproduce the target mismatch

From the inner `rattle/` directory with the pre-guard compiler built at
`e45043e62`, both orders below exited successfully and wrote the same
x86-64 ELF static PIE. The macOS guard added since then should reject both
orders before `whole::write_executable`. Run each command with a fresh
output path to avoid reading stale files.

```sh
work=$(mktemp -d)
for order in first last; do
    if [ "$order" = first ]; then
        set -- -O3 --target aarch64-macos
    else
        set -- --target aarch64-macos -O3
    fi
    "$RATTLE_BIN" build --unproved --threads 2 "$@" --crate-name app \
        --output "$work/$order.o" --library-crates core \
        core="$PWD/library/core/src/lib.rt" \
        app="$PWD/tools/arm64-port/M5-quick/constant.rt,core" --notes </dev/null
    test ! -f "$work/$order.o" || file "$work/$order.o"
done
```

## Three independent paths

- `tools/rattle-mac/build.sh --o3` uses the LLVM route. It takes verified MIR
  into `tools/variant-b-llvm/build.sh` with `macos-arm64 O3 --verdict`.
  The compiler's native instruction selector is outside that route.
- The [M6 product experiment](README.md) extends the Quick development
  generator. `--m6-arm64` selects it when building the compiler.
  In `compiler/cli/rattle/src/build.rt`, `build_listed` calls `specialize`
  and `link` for Quick. Baseline also uses `link`. In
  `build/executable.rt`, `new_program` picks `Program::new_mach_object`
  on macOS. In `compiler/backend/codegen/src/program.rt`,
  `Program::link_shared` selects `whole_mach_object` for that format.
- Direct `rattle build --unproved -O3` follows the native optimizing pipeline.
  The historical path below explains the guard. Paths are relative to
  `rattle/compiler/`.

## Trace of the native optimizing path

1. `cli/rattle/src/config.rt` maps `Level::O3` in `of` to `Config::o3`
   with whole-program or per-crate scope. In `cli/rattle/src/build.rt`,
   `build_listed` selects `Generator::Optimizing`. Before the guard this
   sent all bodies to `build/whole.rt::write_executable`. It constructs
   `backend::Program`, calls `proved::build` and writes the returned bytes
   via `disk::write_executable`. Despite the module name this invocation
   has no proof verdict.
2. `cli/rattle/src/proved.rt::build` calls `backend::build`.
   In `backend/build/src/lib.rt`, `run_stages` runs `passes::run`,
   `optimize::run` and `generate::executable`. Check the outer retry
   loop as well as individual function fallback when adding a target.
3. In `backend/build/src/generate.rt`, `lanes::whole_program` uses
   `Optimizing::compile_proved` and `Worker::compile`. Under
   `backend/codegen/optimizing/`, `worker/src/lib.rt` calls `o3::compile`
   in `src/lib.rt`. It combines a wrapper from `to_mid::lower` with the
   result of `o3_pipeline::optimize`. In `pipeline/src/lib.rt` this
   ends in `o3_emit::emit`. The earlier `passes/src/lib.rt::run_once`
   already selects and allocates machine operations. See the explicit
   `x64_select::lane_set()` in `select_by_counts`. Replacing only the
   file writer risks mixing instruction sets within a single function.
4. `generate::executable` hands the pieces to
   `backend/codegen/src/linked.rt::executable_beside`. After checking
   copies, building runtime objects with `with_runtime` and checking
   thread locals, it calls `link::link`. That function in
   `backend/link/src/lib.rt` promises `IsStaticPie`. This bypasses the
   Mach-O format selection used by Quick and baseline.

## First safe increments

1. Keep the early check in `compiler/cli/src/arguments.rt` until each
   writer supports ARM64. [target.sh](../M5-quick/target.sh) exercises
   build, object and executable verdict with both flag orders, both scopes
   and both fallback policies. It checks incremental and watch separately.
   The MIR-only verdict and baseline object probes must reach input
   validation. The script also compiles a real baseline Mach-O object.
   These checks use an ARM64 compiler. Linux O3 needs a Linux compiler.
2. Add an experimental **unproved** ARM64 path after MIR optimization.
   Start with a single core-only program. Carry an explicit output target
   through retries. Reuse the native baseline generator for every function
   initially. Split preparation from ELF output in `executable_beside`,
   preserving checks for copies, entry, TLS and roots. Follow
   `program.rt::link_hosted_mach_object` for `Starter::MacosArm64`
   and `link::link_macho_object`. Keep the ELF proof contract intact.
   Report the MIR rewrites and zero native optimized functions separately.
3. Introduce an ARM64 selector, register constraints and emitter before
   x64 selection. Start with a leaf that adds a constant to a runtime
   argument. Audit its wrapper, argument and result registers. Decline
   unsupported operations to **ARM64** baseline with a reason. Require a
   nonzero optimized count and inspect the named function in disassembly.
4. Require an arm64 Mach-O object with `_main` and valid relocations.
   Link with clang and the Darwin runtime, then compare exit code, stdout
   and stderr against baseline. Exercise signed overflow, branches, spills,
   calls, callbacks and the 17-crate assembler fixture before considering
   a default change. Keep MIR verification claims separate from native
   machine-code correctness.

## Whole-program fallback test

From the inner `rattle/` directory, run the same 17-crate assembler
fixture through the experimental native compiler and baseline.

```sh
python3 -B tools/arm64-port/M5-quick/compare-std.py "$RATTLE_BIN" --native-o3
```

The [native O3 tests](../M6-native/#direct-signed-mach-o-output) now
compare the signed Rattle executable with Apple-linked O3 and baseline.
The 17-crate assembler selected three whole functions among 127 and
rewrote instructions in 84 others. Removing [unit-stride multiplies](../M6-stride/)
reduced the O3 text section from 718,608 to 714,640 bytes.
[Power-of-two scaling](../M6-stride-power/) reduced it further to 713,776 bytes.
Baseline used 354,288 bytes. These counts describe this fixture.
They do not establish a speedup. The [object tests](../M6-native/#separate-objects)
also exercise separate and merged crates through both linkers.

### Earlier fallback-only measurement

On an earlier December 21 experimental build the programs agreed on exit and both
output streams. The selector reported zero replacements. Only two
`arm64_encode` text symbols survived as separate definitions in the optimized
object, `imm::bitmask` and `imm::materialize`. Neither has the two matching
integer inputs and result required by that version of the selector. This run exercises
fallback. Use the native fixture above to check actual selection.

The linked text grew from 354,288 to 740,432 bytes in this program. Check
the inlining policy and baseline emission of optimized MIR before considering
a default change.

## Execution and size comparison

On 22 December 2026, two batches on an M3 Pro compared the same retained
Apple-linked programs in each mode. Each row uses one compiler revision
for both baseline and O3. Times are whole-process medians in milliseconds
for the first and second batches. Sizes are Mach-O text bytes.

| Program | Revision | Baseline ms | O3 ms | Baseline bytes | O3 bytes |
|---|---|---:|---:|---:|---:|
| 17-crate assembler | 8385da70f | 243.3 / 239.9 | 17.4 / 17.5 | 354,288 | 713,776 |
| 18-crate zlib round trip | f2cf096b9 | 369.3 / 4365.1 | 59.3 / 780.3 | 794,548 | 674,564 |
| 19-crate zlib compress | a46e8b2f9 | 27.6 / 31.7 | 8.5 / 10.0 | 724,884 | 646,580 |

The [assembler harness](../M6-forward/runtime.py) ran 24 measured launches
per mode per batch. Against an earlier O3 build, median paired time ratios
were 1.016 and 1.045. The [zlib harness](../M6-zlib/) used six alternating
samples of two launches each after warmups. Both batches ran alongside
other builds. The large variation for round trips makes absolute timings
unreliable. O3 finished sooner than baseline in all six comparisons, but
assembler text roughly doubled. These results cover two workload families
and several development builds. They do not justify a default change.
