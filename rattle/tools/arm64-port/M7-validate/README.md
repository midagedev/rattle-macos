# Validate linked ARM64 functions against proved MIR

A proof about a Rust-like source function is useful only if the machine
code keeps the same behavior. This experimental check starts with a
specific program built with `--prove`. It checks named functions in the
signed executable against the **actual MIR file written by the verdict**.
A failed check stops the build before it publishes the executable.

| Build option | Supported code | What it checks |
| --- | --- | --- |
| `--validate-entry` | `main` directly calls a supported `u8` function with one literal | The entry ID, target, argument, both returns and both stack checks |
| `--validate-leaf NAME` | Strict unsigned addition or subtraction with a constant or two parameters | All safe inputs, register result, frame and stack check |
| `--validate-leaf NAME` | Two unsigned inputs with `&`, `^` or `\|` | Bitwise result for all inputs and the flags used by this model |
| `--validate-leaf NAME` | `==`, `!=`, `<`, `<=`, `>`, `>=` on two unsigned inputs | Boolean result, including its representation in X6 |
| `--validate-leaf NAME` | `if x < y { x } else { y }` or the `>` version | Both arms, the jump to the common return and the larger stack frame |

Both options imply `--prove`. They can be combined. Inputs have the same
type, one of `u8`, `u16`, `u32` and `u64`. Comparisons return `bool`.
The other functions return the input type. The selected function must
match one of the supported MIR and ARM64 forms. Unsupported requests
stop the build. Ordinary builds are unchanged.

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
/opt/homebrew/bin/bash tools/rattle-mac/build.sh "$example/entry.crates" --validate-entry -o "$work/entry"
code=0
"$work/entry" || code=$?
test "$code" -eq 42
```

This [entry function](entry/src/main.rt) calls [a library function](mylib/src/lib.rt)
that subtracts 130 from 172. The example returns 42 as its exit status.
The checker discovers the target from the verdict. It also works for the
[addition example](../../../tests/rattle-mac/prove-std.crates) with `41 + 1`.

To check individual functions in a larger program, name them explicitly.

```sh
/opt/homebrew/bin/bash tools/rattle-mac/build.sh "$example/crates" -o "$work/app" \
  --validate-leaf mylib::medium --validate-leaf mylib::bottom
"$work/app"
```

Repeat `--validate-leaf` for each function. The build prints the location of
`report.json`, which records the SHA-256 digests of the verdict and the
executable. The build rechecks both digests before publishing the file. The AnTT project sits beside it. To run the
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

The [two-argument example](pair/src/lib.rt) checks the input registers
independently. The [caller](pair-app/src/main.rt) also exercises a byte
constant and a shifted 64-bit constant in separate libraries.

```sh
/opt/homebrew/bin/bash tools/rattle-mac/build.sh "$example/pair.crates" -o "$work/pairs" \
  --validate-leaf mylib::medium --validate-leaf wide::minus64_shift \
  --validate-leaf pair::diff64 --validate-leaf pair::sum8
"$work/pairs"
python3 -B "$example/check.py" "$work/pairs" pair::{sum,diff}{8,16,32,64} \
  --work "$work/pair-evidence"
```

Use `--proof-dir BUILD/prove` if the build used a custom `--work BUILD`.
With `--mutations` the checker must also reject modified inputs. The
[wrapper tests](wrapper.py) exercise success, multiple names, an absent
verdict after a previous success, an unsupported function, duplicate
requests, missing checker output and incompatible build modes. Run
`python3 -B "$example/wrapper.py" --retained "$work/app"` to replay those
checks with the example's driver outputs. Include
`--retained-entry "$work/entry"` to replay the entry check with the leaf
also named explicitly.

## What is proved

1. [Directory.antt](Directory.antt) reads an index over all functions and
   declarations from the verdict pages. It checks the counts, lengths,
   adjacent boundaries, distinct item IDs and trailer. The selected item
   must be in a function list and its name and path-derived ID must match.
   AnTT recomputes both the outer and nested checksums with the
   [upstream checksum operation](../../../compiler/encoding/specs/Checksum.antt).
   The negative tests recompute the outer checksum when they damage an
   internal field, so a stale checksum alone cannot explain the rejection.
2. [Bridge.antt](Bridge.antt), [Wide.antt](Wide.antt) and
   [Pair.antt](Pair.antt) compare the entire packed arithmetic body. The accepted
   shape fixes the argument and result types, locals, strict arithmetic,
   operand order, literal or second parameter and return. The proof uses Rattle's
   [function semantics](../M7-denotation/src/Leaves.antt) and [unsigned widths](../M7-denotation/src/Wide.antt).
   [Logical.antt](Logical.antt) checks the bitwise operators.
   [Compare.antt](Compare.antt) relates the Boolean value to the register.
   [Select.antt](Select.antt) checks the conditional and both assignments.
3. [Machine.antt](../M7-grammar/Machine.antt) reads the complete executable
   as pages and checks the supported Mach-O layout. The [symbol proof](../M7-symbols/)
   binds the requested name plus `.thunk` and the stack trap `_overflow`
   to unique symbol table entries. AnTT reads the instruction words
   from those addresses under the initial read and execute permissions.
4. The [ARM64 leaf model](../M7-validate-leaf/) checks every word
   including RET, and the breakpoint. The constant forms have 16 or 17
   words. Two-argument code ranges from 19 words for a 64-bit sum to 33
   for a narrow conditional. With sufficient stack space (128 bytes for
   the conditional, 112 otherwise) and safe operands, the return in X6
   agrees with `run_function` and SP, FP and LR are restored. The
   shortage case follows the branch to the breakpoint and checks the
   saved register state. It ends before Darwin handles the exception.

5. [Call.antt](Call.antt) links the MIR entry ID and the callee ID to
   their symbols and the signed displacement of BL. It checks the 15
   caller instructions and the entire callee. Rattle's
   [function semantics](../M7-denotation/src/Call.antt) produce a call
   request, the callee result and the caller's continuation. The result
   agrees with X6 for every admissible entry state with 208 bytes of
   stack. The [byte memory proof](../M7-validate-leaf/src/Bytes.antt)
   checks the stack writes, reloads and alignment for this path, plus
   the two defined stack shortage cases. The [load-address proof](../M7-validate-leaf/FetchSlide.antt)
   checks executable reads for both functions and the trap at every
   nonnegative 4-byte-aligned slide that keeps the whole `__TEXT` segment
   within 64 bits. The branches, return value and stack checks still agree.

6. [Program.antt](Program.antt) uses the [verdict directory](../M7-resolve/Lookup.antt)
   for both function lookups. Given a decoder that reads the two selected
   bodies as specified and a successful initial memory placement,
   `entry-outcomes` constructs a possible execution in Rattle's
   [thread model](../M7-resolve/). Its return value equals the ARM64
   result. It also constructs the model's stack-exhaustion alternative.
   These are `MayEnd` witnesses. They do not prove that every execution
   terminates or that Darwin allocates the required stack.

## Trust and limits

The constant must fit in the result type and be encoded directly as a
12-bit immediate, optionally shifted left by 12. Functions that require
a separate register for the constant are outside this check.

This is translation validation for the requested functions. It does not
certify the compiler for arbitrary inputs. It assumes a trusted checkout,
compiler frontend, proof driver, verdict, cache, AnTT kernel and native
extensions. Python reads the files, performs its own checksum check and
stages the AnTT project. The proof matches exact supported MIR byte
templates to the corresponding semantic functions. The separate
[native decoder check](../M7-denotation/) uses the generated MIR grammar. The checker uses the native linker's current command order
and section layout. File authenticity and signature enforcement depend
on the host. The function table comes from the verdict. The program's
declarations, statics, system calls and foreign code are parameters.
The examples link heap statics, so successful initial memory placement
is an explicit precondition.

The ARM64 model uses logical stack cells, an entry-relative PC, a stack
limit in X27 and file addresses before relocation. Only the direct entry
check also covers a uniform slide of `__TEXT`. Execution assumes
a valid ABI entry state, aligned and writable stack memory, SP below
2^63, correct hardware semantics and a loader that preserves the checked
text. Standalone leaf checks assume safe arithmetic. The entry check verifies
that the actual argument is safe for the selected operation. The result
does not cover arbitrary source contracts, other call paths, unmodeled
registers, process startup or concurrency. It excludes Quick,
O3, foreign code and arbitrary Darwin behavior.
