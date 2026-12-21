# Choosing a Rattle port for Apple Silicon

Snapshot of 21 December 2026. These are independent community projects.
We checked the linked sources and release notes. We ran the local tests
for this fork only. We have no common performance benchmark for these ports.

| If you want to… | Start here |
| --- | --- |
| Install a prebuilt compiler and standard library with Homebrew | [punnerud/rattle-macos](https://github.com/punnerud/homebrew-rattle#run-your-first-program) |
| Use an integrated native ARM64 `-O3` command or produce a macOS dynamic library | [xymoxy/rattle](https://github.com/xymoxy/rattle/blob/673f0feae7dea7b706f32be480787e8fc423f148/rattle/bootstrap/macos/README.md) |
| Study a general proof relating baseline ARM64 functions to MIR | [roscopeco/rattle, arm64-verified](https://github.com/roscopeco/rattle/blob/7eb3e8ec9525c117aa5891d245db41816c828721/rattle/compiler/backend/arm64/README.md) |

## What the differences mean

**Building and linking.** Both this fork and xymoxy can emit signed Mach-O
executables with their own linkers. We document a [bootstrap compiler
fixpoint](ARM64-MACOS.md) across Linux and macOS and ship the full compiler
as a [single native binary with a separate prebuilt standard library](https://github.com/punnerud/rattle-macos/releases/tag/rattle-native-aarch64-macos-2026-12-20).
Xymoxy reports identical stage 3 and 4 **full compiler** binaries and uses
a separate AnTT facade library. The stage numbers refer to different builds.
Reproducing a compiler byte for byte does not establish that it generates
correct code.

**Optimization.** Xymoxy’s [ARM64 build path](https://github.com/xymoxy/rattle/blob/673f0feae7dea7b706f32be480787e8fc423f148/rattle/compiler/cli/rattle/src/proved.rt#L124-L161)
runs MIR optimizations before native emission. It skips these passes for
library output and rejects that combination with `--no-fallback`. This fork
offers [Quick](../tools/arm64-port/M5-quick/) for development in a source build
and an [experimental LLVM route](../tools/arm64-port/M6/OPTIMIZING.md).
Our [native O3 experiment](../tools/arm64-port/M6-o3/) exercises integer
functions through the Mach-O linker. The regular native macOS `-O3`
command remains disabled.

**Calling from other languages.** [Xymoxy v0.1.4](https://github.com/xymoxy/rattle/releases/tag/v0.1.4-arm64-macos)
supports macOS dylibs and ARM64 Linux library output. Our checkout builds a
[static archive](../tools/rattle-mac/README.md#standalone-arm64-static-library-for-c-and-rust)
from multiple Rattle crates and tests [C and Rust consumers](../tests/rattle-mac/library/).
The host must initialize the runtime and respect the [FFI assumptions](FFI-REVIEW.md).
This wrapper is separate from the December 20 binary release.

**Verification.** This fork and xymoxy verify programs through MIR. Our
[ARM64 proofs](../tools/arm64-port/M7/) also cover instruction families,
relocations and a concrete nested call. Roscopeco goes further on general
baseline function correctness under explicit model and layout assumptions.
Its [remaining obligations](https://github.com/roscopeco/rattle/blob/7eb3e8ec9525c117aa5891d245db41816c828721/rattle/compiler/backend/arm64/README.md)
include the real loader, process startup and concurrent execution. Its
[LLVM branch](https://github.com/roscopeco/rattle/tree/macos-arm64) has a
different trust boundary. None of these results establishes a complete
proof of arbitrary macOS processes running on Apple Silicon.
