# Variant B: Rattle MIR to LLVM IR

## Experimental ARM64 verdict route

On native ARM64 macOS, `tools/rattle-mac/build.sh app.crates -o app --o3` now runs the usual proofs,
requests the whole-program MIR from the successful verdict, and compiles it through this prototype and
clang `-O3`. The `--verdict` command-line mode of `mir2ll.py` consumes the complete verified file (all
crates and the entry point), validates its native checksum, and requires strict lowering. The target
must match the target of the verdict. It also handles explicit large array constants using their
uniform element layout. See [the native driver](../rattle-mac/README.md#commands) for usage and limitations.
The LLVM translation and generated machine code still do not have a formal proof. A successful
Rattle verdict establishes the source program's MIR-level guarantees, and the build consumes that exact
MIR. The rest of this document records the original prototype study.

This folder is a study, not a backend. It asks whether a backend that turns Rattle's MIR into LLVM IR is worth building, so that a Rattle program could reach every target LLVM has. The study uses a prototype to answer with evidence.

MIR's meaning stays as it is. What a program built this way loses is the backend's proof: nothing is proved of `mir2ll.py`, LLVM, `rt/` or the C library. That is where the arm64 port's own backend already stands.

Everything was done on an Apple M3 Pro (11 cores), on 19 December 2026, under a load average of 14 to 18 from other agents. Nothing was installed. Git state was not changed: everything here is new and untracked.

## Answers in short

| Question | Answer |
|---|---|
| MIR access | The native compiler's existing `mir` step writes each crate's `(Unit, Foreign)` as bytes. `mirdec.py` (439 lines) decodes all of it. Its grammar is copied from `compiler/mir/src`, and every crate's bytes are consumed exactly, up to the checksum. |
| Prototype | `mir2ll.py` (about 2,100 lines) is a whole-program monomorphizing lowering from MIR to textual LLVM IR, with `layout.py` (Rattle's layout rules) and `rt/` (about 260 lines of C). |
| Native arm64 | The six study programs all pass at O0 and O2: exit 42, arithmetic, a loop, a panic (SIGILL with Rattle's message), a Vec/String through std, and `println!` through std. |
| x86_64-linux | All six pass on Modal (Debian 12, gcc 12.2 link, gVisor kernel). Their objects come from this Mac. |
| x86_64-windows-msvc | COFF objects are built and a workflow is written. **Not run**: the rules forbid pushing. |
| M1 ladder | **139 of 156 pass.** The other 17 are blocked by run-time tables and type-depth stress tests. No program that builds and runs to its end gives a wrong result. |
| Speed | On three programs, LLVM -O2 and -O3 take 2.6x to 140x less CPU time than the baseline arm64 code (table in Phase 5). |
| Rust interop | Both directions work over the C ABI. Cross-language LTO **does inline across the boundary**: Rust into Rattle, and Rattle back into Rust. |
| Rust dialect under rustc | 88 of 118 dialect test programs pass rustc's checks, after two mechanical edits and a two-line `main` shim. 85 of those 88 run the same as under Rattle. |
| Real Rust crate through the dialect | `antt-meter` (509 lines: std, threads, `Mutex`, `Instant`, files) compiles unmodified to MIR. |
| **Rust fallback on the Mac, usable now** | **Rattle's native arm64 backend plus `extern "Rust"` works today, with no LLVM backend.** `tests/ffi/rust/handles` (a Rattle program that holds a Rust `String` wrapper) was built with the native backend, plus `rattle shims` and plain rustc. It links and exits 42. Only the glue is missing. See [the Rust fallback on the Mac](#the-rust-fallback-on-the-mac-what-to-ship-first). |
| Recommendation | **First, ship `rattle-mac build`:** native Rattle, with Rust crates through `extern "Rust"` and `extern "C"`. That is the next package below, about 1 week. Variant B is worth doing later as an **unproved, external** backend, for reach: Windows x86-64 first. Do not make it a backend inside the compiler yet. |

## The Rust fallback on the Mac: what to ship first

The user's priority is a Rattle that works well on the Mac and can fall back to Rust. That does not need the LLVM backend. The shortest path uses what the port already has:

- the native arm64 backend (W8.1/W8.2);
- Rattle's existing `extern "Rust"` interop (`compiler/backend/abi/ffi/README.md#rust`): `rattle shims` writes the Rust side;
- `extern "C"` (`tests/ffi`), for anything else.

### Evidence: it works today, done by hand

`tests/ffi/rust/handles` is a core-only Rattle program. Through `#[rust_path = "code"] extern "Rust"` it uses an opaque Rust type `Text` (a `String`) with `Text::default`, `Text::push` and `Text::as_str`, and its drop. It was built natively on the Mac as follows:

```
S=/Volumes/StorSSD/rattle/scratch/variant-b R=/Volumes/StorSSD/rattle/rattle   # outputs: $S/bench/native-handles, $S/work/extern-rust
# 1. Rattle crates with the native backend (W8.2's hook: selfbuild + link --unproved). The final ld
#    fails, as it must, on the four undefined _rattle_shim_handles_* symbols, but handles.linked.o is made.
STORE=$S/bench/store SLOT=none COMPILER=$S/bin/bootstrap RATTLE=$R JOBS=1 \
  $R/tools/arm64-port/W8.2/native-a64.sh native-handles/crates native-handles/prog
# 2. The Rust side of the imports, and the Rust crate
bootstrap shims --library-crates core,os,access,heap,global,alloc,std --crate-name handles --target aarch64-macos \
  --interface core.interface --codegen-interface core.codegen-interface --output handles.shims.rs main.rt
rustc --edition 2024 --crate-type rlib --crate-name code -O -C panic=abort code.rs -o libcode.rlib
{ cat handles.shims.rs; echo 'extern crate code;'; } > shimroot.rs     # the shims start with #![allow]
rustc --edition 2024 --crate-type staticlib --crate-name handles_shims -O -C panic=abort \
  --extern code=libcode.rlib shimroot.rs -o libhandles_shims.a
# 3. One link: Rattle's object, the port's runtime objects, the Rust staticlib
cc -arch arm64 handles.linked.o store/mac/shim.o store/mac/threads.o libhandles_shims.a -o handles
./handles; echo $?     # 42
```

Steps 2 and 3 are `rust/extern-rust.sh`, written for variant B. Its LLVM half is not done: the `kind 1` (Rust) records' adapters convert values (an opaque type is passed by pointer, and a `&str` as a pointer and a length), and `mir2ll.py` doesn't apply that yet, so the variant B build of `handles` traps.

The ladder already lists `tests/ffi/rust/handles` and `tests/ffi/rust` (rung m2.9) as runnable. W8.2's hook can't pass them, because it has no Rust link step; this is that step.

### How a Mac user would invoke it

This is a proposal; nothing of it exists yet. A crates file, as stage0, the ladder and `selfbuild.py` already read it (name, root, dependencies), plus one new kind of line for Rust crates:

```
# app.crates
core     library/core/src/lib.rt
std      library/std/src/lib.rt core ...
code     rust:path/to/code/src/lib.rs          # a Rust crate (or rust:path/to/Cargo.toml)
app      path/to/app/src/main.rt core std code  # app has #[rust_path = "code"] extern "Rust" { .. }
```

Then:

```
tools/rattle-mac/build.sh app.crates -o app            # native backend; Rust crates by rustc
tools/rattle-mac/build.sh app.crates -o app --o3       # the port's O3, where it works
tools/rattle-mac/build.sh app.crates -o app --check-with-rustc   # also build each dialect .rs crate with rustc, run both, compare
```

- **What "fallback" means here.** A crate that Rattle can't compile yet becomes a `rust:` line. The Rattle crates call it through `extern "Rust"`, with their imports' types checked by `rattle shims` and rustc. Nothing else changes. Its examples are a crate that needs `libc`, `unsafe` SIMD intrinsics, or a crates.io dependency that is not ported.
- **What it keeps.** The Rattle crates keep their verdicts, for their MIR. Their contracts on the imports are axioms (`axioms = [...]`, as `rattle_binary` has them). The `rust:` crates are trusted code, exactly as `rust_deps` are under Bazel. `--check-with-rustc` is only a differential test: [Section 3 of Rust interop](#3-the-rust-dialect-under-rustc) shows that about 75% of dialect crates go through rustc, and that it finds real differences.
- **Bazel.** Under Bazel the same thing already exists as `rust_deps` (`bazel/rules.bzl`, `tests/ffi/rust/BUILD.bazel`). The script is for Mac users without Bazel, and it is what the ladder hook can call.

### Next package, to launch as an agent

**M-RUSTFB: `rattle-mac build` with Rust crates (native arm64 backend, `extern "Rust"`).**

- **Scope:**
  - A Bash script, with a small Python helper if needed: `tools/rattle-mac/build.sh CRATES -o OUT [--o3] [--check-with-rustc] [--jobs N]`.
  - For Rattle crates it calls `tools/arm64-port/W6.3/selfbuild.py` (as W8.2's `native-a64.sh` does) and `link --unproved` (`--axioms` if given).
  - For every crate with an `extern "Rust"` block it calls `rattle shims`.
  - For `rust:FILE.rs` lines it calls rustc (`--crate-type rlib`, edition from the line or 2024). For `rust:Cargo.toml` lines it calls `cargo build --offline` for an rlib, with Homebrew rustc 1.97.1.
  - It builds one staticlib root of all the shims, with `extern crate` for each Rust crate.
  - It ends with `cc -arch arm64 linked.o shim.o threads.o lib*_shims.a`.
  - Per P4.3, on macOS the Rattle object has `_main`, so the image is the program and there is no `imports`/`--image` join.
  - Add the same Rust step to W8.2's ladder hook (a copy, `tools/rattle-mac/ladder-hook.sh`) so that rung m2.9 can run.
- **Files:**
  - new: `tools/rattle-mac/{build.sh,README.md,ladder-hook.sh}`, and `tests/rattle-mac/` with 3 example crates files;
  - read: `tools/arm64-port/W8.2/native-a64.sh`, `tools/arm64-port/P4.3/link-image.sh`, `compiler/backend/abi/ffi/README.md`, `tools/variant-b-llvm/rust/extern-rust.sh`;
  - claim nothing tracked, unless the ladder catalog's m2.9 notes need an edit.
- **Tests, all to run natively:**
  1. `tests/ffi/rust/handles` gives 42 (core only, already shown by hand above).
  2. `tests/ffi/rust`, with std, floats and threads, against its `rust_deps = [":helpers"]` and expected output.
  3. A Rattle program that calls a real third-party Rust crate from `third_party/` through `rust:Cargo.toml` (offline), for example `adler2`.
  4. `--check-with-rustc` on 5 dialect tests from `tests/dialect`, with the result table.
  5. The m2.9 rung through the new hook.
  - It needs std's native objects once: about 10 to 30 minutes of selfbuild under load, in the agent's own store. Do not write into W8.2's store; copy it.
- **Size:** about 300 to 400 lines of script plus a README. 4 to 6 working days, most of it the std and Cargo cases and the ladder.
- **Out of scope:** the LLVM backend, Windows, proofs, and the Rust dialect's own gaps.
- **After it:**
  1. M-RUSTFB-2: variant B's `extern "Rust"` adapters (`kind 1` records), so that `--backend llvm` gives the same programs a fast unproved build. About 2 to 3 days.
  2. The variant B packages of Phase 3, starting with the table runtime. The ladder says it blocks all 17 failures.

## Phase 1: MIR access

**The route.** `rattle mir --crate-name N --target aarch64-macos --interface ... --codegen-interface ... --output N.mir ROOT` is an existing step of the native compiler (`compiler/cli/src/arguments.rt`, `steps.rt`). It writes the packed `(Unit, Foreign)` that the backends consume. The file is laid out as follows:

- a header line (`rattle 16b96ddcacc02e5e mir`);
- the limits;
- two compact lists of `Named` items: an `u64` id, the name, and the packed item, counted in bytes;
- the foreign names;
- an 8-byte checksum.

`mirdec.py` implements the `Pack` encoding as `compiler/mir/src/{pack,packed,raw}.rt` define it:

- an enum is a tag byte;
- an `u32` is one byte below 255, or 255 and then 4 bytes;
- an `u64` or `ItemId` is 8 bytes, little-endian;
- an `i64` is a sign and a magnitude;
- an `u128` is a kind byte and then its parts;
- a `RawList` is counted, and a `Constants` list of count 0 is raw bytes.

Every crate decodes with every byte used:

| Crate | Functions | Declarations |
|---|---|---|
| core | 10,149 | 5,044 |
| std | 7,328 | 4,874 |
| alloc | 500 | 278 |
| heap | 336 | 36 |
| os | 53 | 9 |

`global` and `access` decode too. `python3 mirdec.py X.mir` prints MIR as text; the dumps are in `scratch/variant-b/work/lib/*.mir.txt`.

`cli/listing` (`listing terms`) can also print MIR, but as AnTT terms, and it needs antt. The byte route needs only the compiler.

**Why it is faithful.** It reads exactly what `backend/codegen` reads, after every front-end pass, the borrow checker and elaboration. Nothing is re-derived. Two things outside MIR were reconstructed from the compiler's sources:

- **The layout rules.** `layout.py` transcribes `logic/semantics/Layout*.antt` and `Rules.antt`: niches, a tag in front or in a niche, `best_plan`, `repr` and `hides_niche`. Subtraction on natural numbers clamps at 0, as in the logic.
- **`extern "C"`.** The compiler lowers an extern item to a `generated_*` record static plus a call to `PATH::adapter`, which the linker would write. `mir2ll.py` reads those records: an import becomes a direct C call, and an export keeps its C name. The adapter's id is `foreign_id` (FNV-1a over `"extern"` and the name, as `compiler/base/src/item.rt` computes it).

**What making it permanent costs.** There are two ways:

1. **Keep the bytes and keep the tool outside the compiler.** It needs a version check on the header hash (`16b96ddcacc02e5e`) and a test that decodes the library on every MIR change. That is about one day.
2. **A `--emit llvm` step inside the compiler, in Rattle.** It would reuse `backend/codegen`'s walk and the compiler's own layouts instead of `layout.py`. It would be about 3,000 to 4,000 lines of Rattle, with no proof obligations beyond safety. It removes the risk of two copies of the layout rules drifting apart. That is about 3 to 4 weeks. A textual MIR dump step would be the cheap half of it, about 2 days, and is useful by itself.

## Phase 2: the prototype

### Design (`mir2ll.py`)

- **Monomorphized from `main`.** Each instance is queued and named `PATH.hash(args)`. Generic code is not compiled once against tables, as the baseline does: see Phase 3.
- **Memory.** Every MIR local is an `alloca` with the Rattle layout's size and alignment. Scalars are SSA values when read. Aggregates stay in memory, are moved with `memcpy`, and are built and taken apart through `layout.py` offsets, including the tag or niche of an enum. `mem2reg`/SROA cleans this up at O1 and above.
- **Calls.** An aggregate argument goes as a pointer to a copy the caller makes. An aggregate result goes by `sret`. A scalar uses LLVM's C convention.
- **Control flow.** MIR's structured `Block`, `Loop`, `Exit(n)`, `Cond`, `Switch` and `WithStorage` become basic blocks. `Exit` counts only `Block` and `Loop` levels, and `Exit 0` in a loop continues it, as in `logic/semantics`.
- **Integers.**
  - Wrapping and checked operations come out as MIR spells them. Wide operations give `(value, overflow)` or `(low, high)`.
  - Shifts are masked.
  - Division traps on 0, and `MIN / -1` wraps, so no LLVM UB is reachable.
  - `--proved` adds `nsw`/`nuw` on MIR's `Strict` arithmetic. It also turns `Unreachable` into LLVM `unreachable` instead of a trap. Use it **only** for a crate with a verdict, since `Strict` is the proof's claim, and the baseline doesn't check it (`number/scalar.rt`).
- **Statics.**
  - Constants are encoded to packed structs, with pointer relocations.
  - Thread-locals use LLVM `thread_local`.
  - `input_bounds` (static 2001) is the runtime's `rattle_input_bounds`.
- **System calls.** std makes Linux x86-64 calls by number (`runtime/src/calls.rt`). `--sys-c` writes one C wrapper per call used, such as `rattle_sys_write`, and these call `rattle_os_syscall(number, a0..a5)`. `rt/sys_darwin.c` passes the call to the existing Darwin shim (`rattle_linux_call`, `backend/runtime/darwin/shim.c`). `rt/sys_linux_x86_64.c` uses the `syscall` instruction. `rt/sys_windows.c` answers `write`, `writev` and `exit`, and gives ENOSYS for every other call.
- **Aborts.** As with Rattle's backends, a panic (`UserAbort`) dies by SIGILL (`udf #0` or `ud2`), and the other aborts die by SIGTRAP. `report` writes the panic's message to stderr.
- **SIMD.** MIR's `Vector` operations are lowered **a lane at a time**, as scalar code. This is correct and simple, but it is not vector code. See Phase 3.
- **Not lowered**, each a trapping stub reported in `OUT.report.json`:
  - `WithWitness` (opening a `dyn` at run time);
  - generic arguments `FromTable` (a `dyn`'s generic method);
  - `constant Table`;
  - `Entry::Resume` (coroutines, so async);
  - a few rare casts.

`rt/rt.c` (205 lines) holds:

- `main`, which records the inputs;
- the stack guard handler;
- the page map and unmap calls (mmap or VirtualAlloc);
- wait and wake (`__ulock` on macOS, futex on Linux, WaitOnAddress on Windows);
- thread spawn (pthread or CreateThread).

### Build

```
# MIR for an app crate (the native compiler's mir step; library MIR made once the same way)
bin/slot.sh tools/variant-b-llvm/mirstep.sh vec.mir vec tools/variant-b-llvm/tests/vec.rt core os access heap global alloc std
# lower, compile and (on macOS) link
tools/variant-b-llvm/build.sh out/vec macos-arm64 O2 lib/core.mir lib/os.mir lib/access.mir lib/heap.mir lib/global.mir lib/alloc.mir lib/std.mir vec.mir
```

`build.sh` takes these targets:

| Target | Triple and system layer |
|---|---|
| `macos-arm64` | `arm64-apple-macosx13.0.0`, `target-cpu=apple-m1` |
| `linux-x86_64` | `x86_64-unknown-linux-gnu`, `x86-64` |
| `linux-arm64` | `-march=armv8.1-a -mno-outline-atomics`, so atomics are LSE as MIR assumes; no system layer yet |
| `windows-x86_64` | `x86_64-pc-windows-msvc` |
| `windows-arm64` | `aarch64-pc-windows-msvc` |

### Results

The six programs are in `tests/`. The scratch folder is `/Volumes/StorSSD/rattle/scratch/variant-b/work/apps`.

| Program | What it needs | Functions lowered | macOS arm64 O0 / O2 | Linux x86-64 (Modal) | Windows x86-64 |
|---|---|---|---|---|---|
| `exit42` | nothing | 1 | 42 / 42 | 42 | object built, not run |
| `arith` | integers, structs, enums, references, calls | 30 | 42 / 42 | 42 | object built, not run |
| `loop` | loops, `match`, arrays, `Option` | 23 | 42 / 42 | 42 | object built, not run |
| `panic` | overflow check, then a panic | 21 | 132 (SIGILL) / 132 | 132 | object built, not run |
| `vec` | std `Vec`, `String`, `ExitCode` | 391 | 42 / 42 | 42 | object built, not run |
| `hello` | `println!`: fmt, `dyn Write`, SIMD in `str` | 240 | prints, 0 / 0 | prints, 0 | object built, not run |
| `deep` | unbounded recursion | 23 | 133 (SIGTRAP) / 133 | not run | not run |

`panic`'s stderr is `panicked at .../tests/panic.rt:7:9:` followed by `attempt to add with overflow`. It is the same on macOS and on Linux.

**Linux x86-64.** The command was:

```
MODAL_PROFILE=rattle /Volumes/StorSSD/modal-venv/bin/modal run linux_modal.py --bundle linux-bundle.tar.gz --out linux-result.json
```

It printed:

```
arith 42 '' 0
exit42 42 '' 0
hello 0 'hello from Rattle through LLVM, 40 + 2 = 42\n' 0
loop 42 '' 0
panic 132 '' 0
vec 42 '' 0
wall 0.7 s, estimated $1e-05
```

`file` reports `ELF 64-bit LSB pie executable, x86-64 ... for GNU/Linux 3.2.0`.

The objects were compiled on the Mac (`clang -target x86_64-unknown-linux-gnu`). Debian's gcc 12.2 compiled `rt/` and linked them there.

The first try failed because `__builtin_debugtrap` is clang-only; `rt.c` now uses `int3` and `brk #1`. Modal was called twice. Each estimate was about $0.00001, plus the image build, which is not in the estimate and is a few cents at most.

**Windows x86-64.** `build.sh` makes COFF objects (`Intel amd64 COFF object file`). Their undefined symbols are only `memcpy`, `memset`, `_tls_index`, `rattle_rt_*` and `rattle_sys_{write,report}`.

`windows/make-bundle.sh` packs them into `windows/bundle-windows-x86_64.tar.gz` (32 KB). On `windows-latest`, `windows/variant-b-windows.yml` would:

1. compile `rt/` with the runner's clang under vcvars64;
2. link with lld-link against the MSVC CRT;
3. run each program and check its status and stdout.

**Not run**: the rules forbid pushing.

What to commit to run it:

- copy `windows/variant-b-windows.yml` to `.github/workflows/variant-b-windows.yml`;
- commit it together with `rattle/tools/variant-b-llvm/` (at least `rt/` and `windows/bundle-windows-x86_64.tar.gz`);
- then run `gh workflow run variant-b-windows.yml`.

Expect to fix something on the first run. `rt.c`'s Windows branches have never been compiled, since there are no Windows headers on this Mac.

## Phase 3: the hard parts

Sizes are for this design: an external tool, with textual IR and its own small runtime. "Weeks" means one engineer.

| Part | Where the prototype stands | What is left | Size |
|---|---|---|---|
| **Generics laid out at run time; the table runtime** | Everything is monomorphized from `main`. Layouts come from `layout.py`, the same rules the tables compute. Not lowered: `WithWitness` (a `dyn` opened at run time), `FromTable` generic arguments (31 sites in core's MIR, 138 in std's), `constant Table`. | Monomorphizing is a valid implementation for nearly all programs. It fails on polymorphic recursion and on a `dyn`'s generic methods, which are what tables are for. The route that keeps MIR's meaning is to reuse the table runtime: its procedures are a small structured language that "doesn't depend on x86" (`abi/tables/README.md`), with one compiler to x86 (`assembly/Compile`). A second lowering of those procedures to LLVM IR, with the recipes emitted as constant data by the existing `recipes` crate, would keep its proof of the procedures but not of their compilation. The recipe emission and calling convention must match `abi/tables/model`. | 3 to 5 weeks |
| **Linear types and drops** | Nothing to do in the backend. Linearity is checked before MIR, and drops are explicit calls in MIR. `vec` and `hello` run their drops. | Nothing in the backend. LLVM keeps calls with effects, so drops are neither duplicated nor removed. | 0 |
| **SIMD** | `Vector` operations (`EachLane`, `AllOnesIf`, `Select`, `Shuffle`, `FromArray`/`ToArray`, `ToBitmask`, `Fold`, `LaneIndices`) are lowered lane by lane, as scalar code. Core has 781 vector statements, used in `str`, `slice` and `cmp`. | Lower them to `<N x iK>` vector types, `shufflevector`, `select`, `icmp` and `llvm.vector.reduce.*`. Map `TopBits` to a sign compare and `ToBitmask` to a compare plus bitcast. Float lanes need MIR's NaN rules, checked against LLVM's `fadd` and friends. `GetLane` and the float `AllOnesIf` are not done. | 1 to 2 weeks |
| **Atomics and the memory model** | MIR has only acquire, release, acquire-release and SeqCst; it has no Relaxed (`logic/semantics`). These map one to one onto LLVM's `acquire`/`release`/`acq_rel` and `seq_cst`, and `fetch_*` onto `atomicrmw`. AArch64 is given LSE (`apple-m1`, or `-march=armv8.1-a -mno-outline-atomics`), because MIR's model has one-instruction atomics and no LL/SC loops. | A written argument is needed that MIR's per-operation acquire/release is at least as strong as C++11's for each mapping. Threads also need testing (the ladder's m2.6: 123 programs). | 1 week |
| **Async and pinning** | `Entry::Resume(place, local, n)` is not lowered. It is never used in the library's MIR; programs with `async` use it. | The coroutine is already a state machine in MIR: load the tag and jump to one of `n` labels (`Statement::Label`), none of them inside a `WithStorage`. In LLVM that is a `switch` in the entry block, plus blocks for the labels, with no `llvm.coro`. Pinning is a matter of types, not of the backend. | 1 week |
| **Stack overflow** | Every function has `"probe-stack"="inline-asm"`, so a large frame touches each page. `rt.c` installs a SIGSEGV/SIGBUS handler on a `sigaltstack` that turns a guard-page fault into SIGTRAP, as Rattle's backends report it. `tests/deep.rt` exits 133 (SIGTRAP) at O0 and at O2. | Windows: LLVM already calls `__chkstk` for large frames, but a vectored exception handler for `EXCEPTION_STACK_OVERFLOW` (and `SetThreadStackGuarantee`) is not written. Threads: the guard pages and sizes of spawned stacks need checking against `--stack-size`. | 3 to 5 days |
| **Unsafe code and LLVM UB** | See the list below. In short, the prototype gives LLVM no fact that MIR doesn't guarantee. | Keep that discipline as the lowering grows, and test it with `opt -passes=verify` and alive2-style spot checks. | ongoing |
| **The Windows OS layer** | `rt/sys_windows.c` covers `write`, `writev` and `exit`. | std speaks Linux x86-64 system calls: 301 of them in `calls.rt`, many of them variants. Darwin translates them in `shim.c`, 2,695 lines over libSystem, plus `threads.c` (290). Windows needs the same personality over Win32/NT: files and handles, `stat`, directories, time, processes, environment, threads and TLS, futex as `WaitOnAddress`, sockets as Winsock, `mmap` as `VirtualAlloc`, signals mapped to SEH. The errno and path semantics differ most. A Darwin-sized shim, about 3,000 lines of C, gets std's ladder rungs m2.x running. Some calls (`fork`, `splice`, `inotify`) only return ENOSYS. | 4 to 6 weeks |

### LLVM UB: which attributes and flags are on and which are off

On, because MIR guarantees them or because the target needs them:

- `"probe-stack"="inline-asm"` and `"frame-pointer"="non-leaf"` on every function;
- `nounwind` (Rattle has no unwinding: a panic aborts);
- `"target-cpu"`, so that LTO may inline across languages (below);
- `-fno-strict-aliasing`.

`--proved` adds only `nsw`/`nuw` on `Strict` arithmetic and `unreachable` for MIR's `Unreachable`. Both are claims of the crate's proof.

Off, because MIR's semantics doesn't promise them:

- **No `mustprogress` and no `willreturn`.** MIR's loops and recursion may run forever, since termination is a precondition of the run and not a promise of the code. A C++-style front end's `mustprogress` would let LLVM delete an infinite loop.
- **No `noalias` on arguments, no TBAA and no `!noundef`.** There is no aliasing model in MIR: `&mut` has no LLVM meaning there, and provenance is per byte.
- **No `inbounds` and no `nuw` on `getelementptr`.** MIR's pointer arithmetic may leave the allocation.
- **No `nsw`/`nuw` and no `exact`** unless `--proved` is given.
- **No `poison`-producing operations on values that MIR reads.** Shifts are masked, division is guarded, and `fptosi` is replaced by MIR's own saturating casts.
- **No `undef` loads, with one exception.** `MaybeUninit` bytes are memory and are read only by `memcpy`. A scalar load of uninitialised bytes is the one place where LLVM's `undef` rules could still bite. MIR's per-byte provenance makes such a read defined but unspecified, and LLVM makes it `undef`, which may differ at each use. The fix is `freeze` after such a load. It is not done yet, and it matters only for code that reads uninitialised integers, which proved code doesn't.

## Phase 4: the M1 rung of the ladder

`run-ladder.sh WORK [SHARDS] [SKIP.tsv]` runs `tools/arm64-ladder/run.sh` over rungs m1.1 to m1.4 with `ladder-hook.sh` as the compiler. It uses W8.2's `native-catalog.py`, so programs that only stage0 couldn't build are runnable. The hook works like W8.2's `native-a64.sh`: it builds each non-library crate with the native compiler's `interface` and `mir` steps, then runs `build.sh` at O1, and links. The library's MIR is made once.

Four shards share the slot `.buildlock-j`, under nice 10.

**Result: 139 of 156 pass** (m1.1 122 of 138, m1.2 15 of 16, m1.4 2 of 2; m1.3 is empty). Each pass matched its expected status and stdout. The rows are in `ladder-m1-results.tsv`.

The rows are of 22 December 2026, after the fix below, except those of the five type-depth stress tests, which are of the first run and weren't run again. The first run, on 19 December, passed 136.

The first run was in two parts. A serial run did the first 28 programs. It was stopped as too slow, and 27 of its rows were kept. Order 16 was redone, after a fix to the hook: the compiler wants a `--codegen-output` ending in `.rtc`. Then `run-ladder.sh ... 4 ladder-skip.tsv` did the other 129 in 3,743 s.

| What blocks the other 17 | Programs | Count |
|---|---|---|
| **Tables at run time.** The program hits a trapping stub: `generic argument from a table` (a `dyn`'s generic method, `TypeId` and `Any`) or `constant Table`. | `closures`, `tables`, `type_ids`, `copy_brings_drop`, `exposed`, `exposed.o3`, `in_static`, `dyn_methods`, `instances`, `returned/app`, `deep_part`, `derefs` | 12 FAIL (status 133) |
| **Types nested to `max_type_depth`.** These are the tables' stress tests. Monomorphizing them blows up in Python: `RecursionError`, or more than the 1,800 s build limit. | `tables_fit`, `tables_overflow`, `abi/tables/tests/{deep,too_deep,too_nested}` | 2 BUILD-FAIL, 3 BUILD-TIMEOUT |

The first run also had 3 wrong results: `tags/discriminants/proved` (1, wanted 0), `dialect/projected_members` (3, wanted 0) and `language/constants` (0, wanted 42). They had one cause. MIR writes a constant with no fields, or whose fields are all `u8`, as bytes, and the lowering took these for the whole value. So an enum's variant with no fields got no tag, and `Side::Right` in a static or a promoted constant read as `Side::Left`. Now only an array's bytes are its value, and other types get their fields' offsets and their tag. `tests/rattle-mac/llvm-constants.sh WORK` compares these three, and a program of such constants, with the baseline.

The ladder supports two conclusions:

- **The table runtime is the main missing piece**, as Phase 3 says. It accounts for all 17 that still fail.
- **The lowering is still only tested code.** The first run found 3 programs that built and gave the wrong answer. They are fixed, and no wrong result is known now, but nothing shows that there are no others.

## Phase 5: speed, recommendation and claim

### Speed (measured; secondary to the Mac work)

The three benchmarks are core-only and are in `bench/`. Each was built three ways:

- **the baseline arm64 code**: W8.2's `native-a64.sh` with the same compiler (sha256 ed04ae30…), its own copy of W8.2's store, `SLOT=none`, `JOBS=1`;
- **variant B at O2 and O3**;
- **rustc 1.97.1 -C opt-level=3**, on the same source with `#![dialect(Rust)]` removed and the `main` shim.

`bin/timeit.py 5` measured user plus system CPU seconds. The machine was shared, so wall time was too noisy to use. The table gives the least of 5 runs, interleaved. Every build gave the same exit status, so the work done is the same.

| Program | baseline arm64 | LLVM O2 | LLVM O3 | rustc -O3 | baseline / O3 |
|---|---|---|---|---|---|
| `fib` (fib(35), calls) | 0.079 s | 0.034 s | 0.030 s | 0.024 s | 2.6x |
| `collatz` (below 3,000,000: loops, division, checks) | 15.83 s | 1.97 s | 1.79 s | 1.38 s | 8.8x |
| `matmul` (64x64 u32, 300 times: arrays, bounds checks) | 10.27 s | 0.103 s | 0.074 s | 0.046 s | 139x |

The baseline is a simple backend: it keeps values in memory and does not unroll or vectorize. The large ratios on `matmul` and `collatz` most likely come from SROA and register allocation, and from removing the bounds and overflow checks that LLVM can show always pass. That was not profiled. Vectorization explains little: in `llvm-matmul-O3.o`, NEON instructions appear only in the matrix set-up, and the multiply loop is scalar.

rustc stays 1.3x to 1.6x ahead of variant B. Rustc tells LLVM more than variant B is allowed to: `noalias` on `&mut`, `nsw` where it can, `inbounds` GEPs and `noundef`. `fib` is too short for a precise ratio.

### Recommendation

**Do the Mac Rust fallback first** ([above](#next-package-to-launch-as-an-agent)): it needs no LLVM, and Mac users can use it within a week.

**Is variant B worth doing? Yes, as an unproved tier, after that.**

- It reaches the targets that Rattle cannot reach today: Windows x86-64 and arm64, and Linux arm64. The cost is about two engineer-months for the backend (Phase 3 without Windows) plus 1 to 1.5 months for the Windows OS layer.
- It gives an optional fast build on macOS arm64 and Linux x86-64, 3x to 100x faster in CPU time than the baseline code.
- The prototype already runs std programs on two operating systems from one lowering, with no target-specific code in `mir2ll.py` beyond the triple.

**Which targets first:**

1. **Windows x86-64.** No Rattle backend reaches it, and it has the most users. The OS layer is the long part, so start it first.
2. **Linux arm64.** It needs only an `rt/` system layer that turns std's x86-64 numbers into aarch64 numbers and struct layouts, a few hundred lines. The arm64 port's own backend could also get there with that same layer, so variant B is not the only route.
3. **Windows arm64.** It comes once 1 is done, since the OS layer is shared.

macOS arm64 and Linux x86-64 already have Rattle backends (the port's, and the proved x86 one). There, variant B is only a speed option.

**Permanent backend, external tool, or neither?** An external tool for now, and later perhaps a `--emit llvm` step.

- Keep the MIR bytes as the interface (Phase 1, option 1), and keep the lowering out of the compiler's trusted, proved build. Rattle's value is its proof, and a backend in the compiler that is not proved blurs what a verdict covers.
- Port `mir2ll.py` to Rattle as a `--emit llvm` step only once the hard parts are done and the ladder passes. Then it can share the compiler's layouts instead of `layout.py`, and the risk that the two layout copies drift apart goes away. Even then, give it the visible name of an unproved backend, as `--unproved` is today.
- Don't link LLVM's C++ API. Textual IR to `clang`/`llc` keeps the LLVM version a tool choice, and it is what made the Rust LTO below work.

### What may honestly be claimed for a program built this way

> "The program's MIR is the one Rattle's front end produced and checked. Every verdict Rattle gave holds for that MIR under Rattle's semantics. The machine code was produced by an unverified translator (variant B), LLVM X.Y and a C runtime, and no property of it is proved. It is tested: list the tests."

Do not say that the executable is "proved", "verified" or "memory-safe by proof". Do not say that it "has the same guarantees as Rattle's backend". With `--proved`, the claim must also say that LLVM was told the proof's `Strict` facts. A wrong verdict then becomes LLVM UB instead of a wrong value.

## Rust interop through LLVM

Two Rust toolchains are on this Mac:

| Toolchain | LLVM | Use for interop |
|---|---|---|
| Homebrew rustc 1.97.1 | 22.1.8 | The **same LLVM** as Homebrew clang 22.1.8, which compiles variant B's IR. Their bitcode mixes. |
| `nightly-2026-08-15` | 23.1.0 (from `rustc -vV`; the brief said otherwise) | Its bitcode can't be read by LLVM 22. It is useless for LTO with this clang. |

For LTO, pin the rustc whose `rustc -vV` LLVM version equals your clang's.

### 1. The same LLVM, both ways, over the C ABI

- **Rattle program, Rust library.** `tests/ffi_rust.rt` calls `rust_mix` and `rust_sum` through `unsafe extern "C"` and exports `#[unsafe(no_mangle)] extern "C" fn rattle_square`. `rust/rlib/src/lib.rs` (a `no_std` staticlib) defines those two functions, and `rust_sum` calls back into `rattle_square`. The program was linked with `librlib.a` and exits 42.
- **Rust program, Rattle object.** `rust/rmain/main.rs` has its own `main`. It links the Rattle object from `ffi_rust.rt` and `rt.c` built with `-DRATTLE_NO_MAIN`, defines Rattle's two imports, and calls `rattle_square` directly and through `rust_sum`. It prints `rust main: rattle_square(9) = 81, sum of squares = 30` and exits 42.

Only scalars and raw pointers cross the boundary here. For a scalar, Rattle's convention in the prototype is LLVM's `ccc`, so C's and Rust's agree. Aggregates by value across `extern "C"` would need the C ABI's struct rules. `abi/ffi` defines them for the real backends, and the prototype passes aggregates by pointer.

### 2. Cross-language LTO: does inlining happen? Yes

| Route | Result |
|---|---|
| `rustc --emit=llvm-bc` + `llvm-link ffi.ll rlib.bc` + `opt -O2` + clang | **Everything is inlined.** `rattle_main` becomes `ret i8 42`: Rust's `rust_sum` was inlined into Rattle, Rattle's `rattle_square` into it, and the loop was folded. |
| `rustc -C linker-plugin-lto` (staticlib) + `clang -flto=thin` on our IR + ld64 with `-Wl,-lto_library,/opt/homebrew/opt/llvm/lib/libLTO.dylib` | **Everything is inlined.** The linked `_rattle_main` is `mov w0, #42; ret`. |
| The same, but with `clang -flto` (full LTO) on our IR | It links and runs (42), but nothing crosses: `rust_sum` still calls `rattle_square`. rustc's plugin bitcode is ThinLTO (it has a `GLOBALVAL_SUMMARY_BLOCK`), so use `-flto=thin` on the Rattle side. |

The first `llvm-link` and `opt` try did not inline. `opt` has no target machine, so it inlines only between functions with identical `target-cpu` and `target-features`, and rustc sets `target-cpu=apple-m1` while the IR set none. `mir2ll.py --cpu` (set by `build.sh` per target) fixes it.

Inlining across the boundary moves Rust's code into Rattle's functions and the reverse. The resulting machine code is LLVM's: no verdict covers it, just as none covers any variant B code. The Rust code is not checked by Rattle at all.

### 3. The Rust dialect under rustc

`rustc-dialect.sh` copies each test of `tests/dialect` that has a `main` (118 of them) and makes two mechanical edits:

1. it deletes `#![dialect(Rust)]` and renames `.rt` files to `.rs`;
2. it replaces Rattle's `fn main() -> u8` with a two-line shim, `fn main() { std::process::exit(rattle_main() as i32) }`.

Then it runs `rustc --edition 2024 --emit=metadata` on the crate, which checks types, traits and borrows. With `RUN=1` it also builds with `-O`, runs the program and compares the exit status and `expected.txt`.

**Results:**

- **88 of 118 crates are accepted** by rustc 1.97.1.
- **Of the 88, 85 run as under Rattle:** 35 with an `expected.txt` matched it byte for byte, and the rest matched their expected status (0, 21, 42 or 100). Three differ:
  - `messages` needs a command-line argument that the test rule gives. That is the harness, not the language.
  - `tree_model` fails `assertion failed: count.get() == 0` under rustc: a drop count differs. Not investigated.
  - `late_temporaries` is an edition 2021 test. Under rustc 2024 the drop order differs, as expected. Under rustc 2021, rustc **refuses** one tail expression (`E0597` at `assert_ne!(*cell.borrow(), …)`) that Rattle's 2021 rules accept.
- **What breaks the other 30:**

| Cause | Tests | Count |
|---|---|---|
| Rattle-only std paths (`std::lang::rust::native::…`) | `earliest`, `generic_threads`, `loose`, `own_queries`, `shared_statics`, `threads` | 6 |
| Contracts and ghost syntax (`requires { … ≡ … }`) | `mixed`, `rs_files`, `unwrapping` | 3 |
| Linear and pinned receivers (`fn finish(pin self)`) | `async_blocks`, `polls` | 2 |
| Other Rattle syntax: `[C; 0] as Same` | `bounded_defaults` | 1 |
| Other Rattle syntax: `#![dialect(Rattle)]` in a submodule | `clones` | 1 |
| Other Rattle syntax: the tool attribute `#![formatter::skip…]` | `skipped` | 1 |
| Rattle's library differs (`core::ops::DerefSlice`, a default method's `Self: Sized`, a 12-tuple trait impl) | `own_index`, `default_methods`, `loose_library` | 3 |
| rustc is stricter: mutability through an index | `corners` | 1 |
| rustc is stricter: 2024 match-ergonomics borrows | `kept_temporaries`, `resetting_patterns` | 2 |
| rustc is stricter: `gen` is reserved in 2024 | `gen_name` | 1 |
| Multi-crate tests, needing the sibling crates that Bazel gives; not attempted | `conditions`, `dyn_impls`, `exports`, `field_order`, `inferred_homes`, `locations`, `macros`, `scopes`, `written_futures` | 9 |

Linear types show up only as `pin self`. The dialect makes ordinary types droppable, which is why plain Rust gets through.

### 4. The reverse: a real Rust crate through the dialect

`antt/crates/antt-meter` (509 lines) is real Rust that uses std's files, `Arc`, `Mutex`, `AtomicBool`, `thread::Builder` and `Instant`. It was copied to `scratch/variant-b/work/antt/meter` unmodified and compiled by the native Rattle compiler as a `.rs` crate root:

```
mirstep.sh meter.mir antt_meter meter/src/lib.rs core os access heap global alloc std
```

It ran in 1.2 s, exited 0, and gave 62 functions in MIR.

Its `#[cfg(target_os = "linux")]` parts are erased for `aarch64-macos`, so they were not tried. It is a library, and it was not run.

The next crate up, `antt-appendvec`, depends on the `libc` crate and `unsafe` SHA intrinsics, so it was not attempted. This is a sample of one, not a survey.

### 5. What "fallback to Rust" can honestly mean

| Option | What happens | What it keeps of Rattle's guarantees |
|---|---|---|
| **A. Rattle compiles, LLVM generates code (variant B)** | The front end, borrow checker, MIR and verdicts are Rattle's, and the code generator is LLVM. | Every verdict holds **for the MIR**. Nothing holds for the machine code. |
| **B. Link Rust libraries into a Rattle program** (C ABI, optionally with LTO) | Rattle code goes through A, or through a Rattle backend. The Rust code is rustc's. | The Rattle crates' verdicts, for their MIR, **assuming** the Rust side keeps the C contract that `unsafe extern` declares. With LTO, the boundary disappears in the machine code. Nothing holds for the Rust crate. |
| **C. rustc compiles a dialect crate instead of Rattle** | It is possible for about 75% of the dialect's tests after a mechanical shim. It is not possible for anything with contracts, `pin self`, Rattle-only std paths or Rattle's library extensions. | **None.** rustc never sees Rattle's MIR, so no verdict applies, even where Rattle has proved the same source. At best it is the same source tested under two compilers. Running both and comparing them is a cheap differential test of the dialect, and it found three differences already. |
| **D. Rattle compiles existing Rust crates (the dialect)** | It works on the one small crate tried. | Full Rattle treatment for whatever compiles, and verdicts if it is also proved. This is the only direction in which "fallback" adds guarantees. |

What may be said is that **"fallback to Rust" is a build fallback, not a proof fallback**. Proofs hold for Rattle's MIR and nowhere else. Code that rustc or LLVM generates is trusted, whether it is a Rust crate, a dialect crate compiled by rustc, or variant B's output. The supportable products are A and B for reach and speed, D for adoption, and C only as a differential test.

## Files

| Path | What |
|---|---|
| `mirdec.py` | The MIR decoder and text printer. `MIRDEC_CACHE=DIR` keeps a pickle per file. |
| `layout.py` | Rattle's layout rules, transcribed from the logic. |
| `mir2ll.py` | The lowering from MIR to LLVM IR (`--target`, `--cpu`, `--proved`, `--sys-c`, `--report`, `--export-all`). |
| `mirstep.sh` | The native compiler's `mir` step for one crate. |
| `build.sh` | Lowers, compiles, and links on macOS. It caches `rt/`'s objects. |
| `rt/` | The C runtime and the system-call layers for Darwin, Linux x86-64 and Windows. |
| `tests/` | `exit42`, `arith`, `loop`, `panic`, `vec`, `hello`, `deep` (stack overflow) and `ffi_rust` (Rust interop). |
| `bench/` | `fib`, `collatz` and `matmul`. |
| `rust/rlib/` | The Rust staticlib. Build it with `rustc --edition 2021 --crate-type staticlib -O -C panic=abort src/lib.rs`. |
| `rust/rmain/main.rs` | The Rust program that links a Rattle object. |
| `rust/extern-rust.sh` | The `extern "Rust"` glue: `shims`, rustc rlib and staticlib, link. Its LLVM half is unfinished. |
| `ladder-m1-results.tsv` | The 156 M1 rows. |
| `linux_modal.py` | Links and runs the Linux objects on Modal. |
| `windows/` | `make-bundle.sh`, `bundle-windows-x86_64.tar.gz` and the workflow `variant-b-windows.yml` (not pushed). |
| `ladder-hook.sh`, `run-ladder.sh` | The M1 ladder through variant B. |
| `rustc-dialect.sh` | The dialect tests under rustc. |

Scratch, with outputs and logs, is in `/Volumes/StorSSD/rattle/scratch/variant-b`:

- `bin/`: the copied compiler, `slot.sh` and `timeit.py`;
- `work/`: library MIR, apps, rust, `rustc-dialect*` and antt;
- `bench/`;
- `ladder-m1*`.

Native work held `.buildlock-j` under nice 10, with one exception: the first cross build of the six programs for three targets (`bin/buildall.sh`, one process at a time) ran without the slot and without nice for about 6 minutes.
