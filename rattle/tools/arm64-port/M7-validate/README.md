# Validate linked ARM64 functions against proved MIR

A proof about a Rust-like source function is useful only if the machine
code keeps the same behavior. This experimental check starts with a
specific program built with `--prove`. It checks named functions in the
signed executable against the **actual MIR file written by the verdict**.
A failed check stops the build before it publishes the executable.

The checker supports a function that takes an unsigned integer, adds or
subtracts a constant without overflow and returns the same integer type.
It covers `u8`, `u16`, `u32` and `u64`. This is one of the
[eight byte functions](mylib/src/lib.rt) in the test.

```rust
pub fn medium(x: u8) -> u8
    requires { x ≤ 248 } ensures { result ≡ x + 7 }
{ x + 7 }
```

The result covers **every input** that satisfies the arithmetic and stack
conditions for the selected functions. The rest of the program remains
outside this result.

## Try it

Use an Apple Silicon source checkout with Xcode Command Line Tools, a
compatible native Rattle compiler, Python 3.10+ and Homebrew Bash.
If you need the AnTT checker, build it once with Rust and Cargo from the
top of this checkout. No generated bootstrap mounts are needed.

```sh
(cd antt && cargo build --release -p antt --target-dir ../rattle/build/cargo-mac)
```

From the top of the checkout, point `RATTLE_BIN` at your native Rattle
compiler. The first build can take a while to prove the standard library.
The proof cache may be reused on subsequent builds.

```sh
export RATTLE_BIN=/absolute/path/to/rattle-aarch64-macos
export ANTT="$PWD/rattle/build/cargo-mac/release/antt"
cd rattle
example=tools/arm64-port/M7-validate
work=$(mktemp -d)
/opt/homebrew/bin/bash tools/rattle-mac/build.sh "$example/crates" -o "$work/app" \
  --validate-leaf mylib::medium --validate-leaf mylib::bottom
"$work/app"
```

The flag implies `--prove`. Repeat it for each function to check. The build
prints the location of `report.json`. The report records the SHA-256
digests of both files. The AnTT project sits beside it. To run the
proof again on the same checkout use `"$ANTT" check --no-cache -j 1 DIR/src`
where `DIR` contains the report. To check other functions in the same
program, use the files already built.

```sh
python3 -B "$example/check.py" "$work/app" mylib::small mylib::high \
    --work "$work/evidence"
```

The [wider example](wide/src/lib.rt) includes all three larger widths.
The 18 functions use constants 7, 4095 and 4096 to exercise both forms of
the immediate instruction. Run the following in Bash or Zsh.

```sh
/opt/homebrew/bin/bash tools/rattle-mac/build.sh "$example/wide.crates" -o "$work/wide" \
  --validate-leaf wide::plus16 --validate-leaf wide::minus64_shift
"$work/wide"
python3 -B "$example/check.py" "$work/wide" wide::{plus,minus}{16,32,64}{,_edge,_shift} \
  --work "$work/wide-evidence"
```

Use `--proof-dir BUILD/prove` if the build used a custom `--work BUILD`.
With `--mutations` the checker must also reject modified inputs. The
[wrapper tests](wrapper.py) exercise success, multiple names, an absent
verdict after a previous success, an unsupported function, duplicate
requests, missing checker output and incompatible build modes. Run
`python3 -B "$example/wrapper.py" --retained "$work/app"` to replay those
checks with the example's driver outputs.

## What is proved

1. [Directory.antt](Directory.antt) reads an index over all functions and
   declarations from the verdict pages. It checks the counts, lengths,
   adjacent boundaries, distinct item IDs and trailer. The selected item
   must be in a function list and its name and path-derived ID must match.
2. [Bridge.antt](Bridge.antt) and [Wide.antt](Wide.antt) check the entire packed body. The accepted
   shape fixes the argument and result types, locals, strict arithmetic,
   operand order, literal and return. The proof uses Rattle's
   [function semantics](../M7-denotation/src/Leaves.antt) and [unsigned widths](../M7-denotation/src/Wide.antt).
3. [Machine.antt](../M7-grammar/Machine.antt) reads the complete executable
   as pages and checks the supported Mach-O layout. The [symbol proof](../M7-symbols/)
   binds the requested name plus `.thunk` and the stack trap `_overflow`
   to unique symbol table entries. AnTT reads the instruction words
   from those addresses under the initial read and execute permissions.
4. The [ARM64 leaf model](../M7-validate-leaf/) checks all 17 words
   (16 for `u64`) and the breakpoint. With 112 bytes of stack space and safe operands, the return
   in X6 agrees with `run_function` and SP, FP and LR are restored. The
   shortage case follows the branch to the breakpoint and checks the
   saved register state. It ends before Darwin handles the exception.

## Trust and limits

The constant must fit in the result type and be encoded directly as a
12-bit immediate, optionally shifted left by 12. Functions that require
a separate register for the constant are outside this check.

This is translation validation for the requested functions. It does not
certify the compiler for arbitrary inputs. It assumes a trusted checkout,
compiler frontend, proof driver, verdict, cache, AnTT kernel and native
extensions. Python reads the files, checks the MIR checksum and stages
the proof. The checker uses the native linker's current command order
and section layout. File authenticity and signature enforcement depend
on the host.

The ARM64 model uses logical stack cells, an entry-relative PC, a stack
limit in X27 and zero image slide for the file fetches. Execution assumes
a valid ABI entry state, aligned and writable stack memory, SP below
2^63, correct hardware semantics and a loader that preserves the checked
text. The result does not establish reachability, caller preconditions,
unmodeled registers, process startup or concurrency. It excludes Quick,
O3, foreign code and arbitrary Darwin behavior.
