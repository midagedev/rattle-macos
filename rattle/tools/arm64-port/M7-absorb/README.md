# Typed MIR absorption

Run `ANTT=/path/to/antt python3 -B check.py` to check the general proof.
Add `--mir /path/to/all.mir` for packed MIR from the
[M6-lookup fixture](../M6-lookup/source.rt). The driver does not invoke
the compiler. Each proof pass runs with a single worker and no cache.

For both u32 and u64, the two rules are `x & (x | y) → x` and
`x | (x & y) → x`. Both operands are copies of initialized parameters.
Local 3 receives the inner result and local 2 receives the outer result.
The replacement copies parameter 0 to local 2 and removes the temporary.
Both bodies return local 2.

* The arithmetic proof applies the native bit absorption laws to
  RattleLanguage.binary_value. Both intermediate results fit their type.
* The statement proof uses RattleDenotation.run_body and run_function.
  It checks reads, assignments, type layouts and the return. The body
  produces a pure result with no calls, faults or observable effects.
* The four tree theorems establish equality of upstream denotation for
  all in-range inputs. They preserve the function prologue, entry checks
  and return obligations, including any shared failure at entry.
* With a packed fixture the driver runs the actual lookup guard and
  translates both functions into upstream syntax records. The checker
  specializes each theorem to those records. The replacement must also
  match the independently lowered return function byte for byte.

The packed fixture has eight unused trailing variables. The driver
instantiates the proof again with an empty trailing list and checks
denotation equality across the trim. It also constructs the observed O3
order with two variables, assigning the inner operation to local 2,
reading it into the outer operation at local 3 and returning local 3.
A separate statement proof connects that order to the packed original.
The driver reconstructs this shape from the input. It does not read the
optimizer's internal state or establish that every optimization picks it.

Upstream denotation reserves an abstract frame and conditionally reserves
tables. Those events and the entry layout checks agree for these concrete
type lists. This gives no byte count or guarantee that two native builds
overflow at the same stack depth. The guard below concerns the measured
adapter alone.

The packed tests reject unrelated cases and require type mismatches for
altered claims, including an inserted abort and a changed parameter read.
The proof applies only to the indicated bodies and signatures. It assumes
Python extraction and translation of the packed syntax. It does not
establish whole-program substitution or resource usage.

## ARM64 stack guard and return path

Use `--object /path/to/native.o` for the M6 absorption object containing
`app::keep_and32`, `app::keep_or32` and the two 64-bit counterparts.
Both options can be used in one invocation. Without an object the checker
uses explicit instruction constants. The encoding proof checks these
against the bootstrap ARM64 assembler.

The [selector](../M6-o3/select.rt) returns MOV W0,W0 or MOV X0,X0 and RET.
The [adapter](../M6-abi/adapter.rt) replaces this RET with B +4, moves the
result to X6 and emits MOV SP,X29, LDP X29,X30,[SP],#16 and RET.
The object test extracts these six words at offset 28. Each word is
mutated independently in the negative pass.

`Native` links both packed and reordered run_function results to the final X6 for
arbitrary input registers interpreted modulo the MIR width. It therefore
requires no assumption about the high half of a u32 argument. The control
proof uses A64Steps for the branch and RET. DarwinMemory supplies the
readbacks of the saved register pair. The projected register proof also
preserves X1–X28 except X6 and restores the caller's FP and LR.

`Complete` connects the seven entry words to this tail. The guard saves
FP and LR, sets FP to SP − 16, subtracts 48 and compares X6 with the
stack limit in X27. The signed GE test succeeds exactly when
`limit + 64 ≤ SP`, including equality and modular subtraction underflow.
On success the proof supplies the aligned frame to the tail, relates X6
to the original MIR inputs and shows restoration of SP, FP and LR and
return to the original LR. On failure A64Steps follows the untaken GE
and the signed 26-bit branch to the slid `_overflow` address, where the
object must contain BRK #0. The negative pass changes each entry word,
both symbol addresses and the trap instruction individually.

For an older unoptimized object, use `--prefix-object` instead of
`--object` to check only its guard and trap with modeled return tails.
Either mode accepts `--mir`.

The projected model assumes aligned SP ≥ 16, SP and limit below 2^63,
64-bit FP and LR, aligned entry and in-range slid code. The initial
16-byte pair store must be accessible even on overflow. Instruction
fetch, the fixed nonbranch prologue operations, stack accessibility,
the selector's MIR matcher, symbol extraction, linkage and hardware
remain trusted. The overflow proof stops at the trap address.

## Signed executable

Run the linked test with the matching object and executable.

```sh
ANTT=/path/to/antt python3 -B check.py --mir all.mir --object native.o --executable native
```

The driver checks the code signature and requires each of the four
`app::keep_*` symbols to alias its `.thunk`. A single placement delta,
derived from `_overflow`, must translate all four object addresses to
their linked addresses. For the fullabs48 fixture the delta was
`0x100004000`.

[M7-layout](../M7-layout) maps the signed file's section bytes into the
initial RX image. The generated proofs check all 52 adapter instructions
and the shared BRK against the object words. For every four-byte aligned
slide that keeps the text segment in range, each `loaded-*` theorem
instantiates `Complete` with the actual little-endian reads at the slid
PCs and supplies the corresponding address bounds for `SafeStart`.
This includes the overflow jump from each entry plus 20 to the slid
handler. Negative cases alter placement, branch PC, slide, trap PC and
RET for every function.

The proof covers this uniform placement with unchanged PC-relative
instruction words. It assumes correct symbol and load-command extraction,
signature checking and unchanged mapped text. It does not establish
general linker correctness, dyld behavior or reachability from main.

### Calls in the absorption fixture

With `--executable`, the checker also inspects the interval from
`app::main` to `app::keep_and64`. The fullabs14 fixture has 2,644
aligned words in this interval. AnTT classifies each extracted word as a
direct BL with a specific destination, a BLR, or neither. There are 16
BLs to each absorption leaf, 16 to each of the four controls and no BLR.
The Python inventory checks the symbol boundaries, permits just the named
entry and its thunk at each target, and rejects additional BLs to those
four absorption entries in the rest of `__text`. It checks the same
inventory before and after linking. The object has 84 text relocations,
all outside the main interval. A relocation in the caller is rejected
because these BL words are already resolved.

For each of the 64 calls to absorption leaves AnTT checks the RX fetch
of the BL and its continuation at PC + 4. `RoundTrip` proves the slid
target and LR, installs that LR as X30 for `Complete`, and uses the
successful callee path to return to that continuation with the MIR result
in X6. Failure still follows the shared guard proof. The signed image
therefore contributes 382 RX words including the 53 adapter words and seven main prologue words.

Extraction of the census, symbols and relocations is trusted. The census
covers BL and ordinary BLR encodings at fixed addresses. It does not
prove reachability, absence of indirect calls elsewhere, or effects beyond
the modeled continuation. The four control functions are counted
but their bodies are outside this proof.

### Continuation spills

The 64 selected continuations use 258 instructions through the first
reload. Fifteen use STUR and LDUR with negative offsets. The other 49
materialize a negative offset in X17 with MOVN before each STR and LDR.
All 32 narrow results pass through UBFX first. The proof checks each
sequence against the bootstrap encoder. Its memory model specializes
these encodings to an eight-byte little-endian store and load.

`Continued` uses the restored X29 and X6 of `RoundTrip`. With the
derived relation X29 = SP + 2064, each slot lies inside the
caller frame, is aligned to eight bytes and reloads the original first
argument modulo its width. Every byte outside the slot is unchanged
relative to memory after the callee saved its register pair. This
requires accessible stack memory. The proof stops before comparison.

### Caller frame

The signed main prologue saves the pair, sets X29 to the incoming SP
minus 16, subtracts 2064 and compares the candidate SP to X27 using
signed GE. For low-half pointers with room for the initial pair,
`passed` shows that a successful check establishes the frame relation,
including the case where the subtraction could otherwise wrap.

`main-frame` starts a `FrameAt` derivation at the first BL. There are
63 `Progress` proofs between successive absorption calls. Each uses
the proved restoration of SP and X29 from the preceding call, then
checks a list of frame-preserving words at the intervening PCs. The
path takes B.EQ +24 over the early return. Python validates the skipped
exit sequence and extracts the path words from signed text. AnTT
classifies the intervening instructions with a restricted whitelist,
computes the next BL address and proves the frame relation by induction.
`Continued` now takes that path evidence as its premise.

This frame projection assumes the listed non-writeback instructions
have their normal ARM64 effects. It does not prove that a comparison
succeeds, that any particular path is reached, or that memory accesses
cannot fault. The extracted path words outside the RX set are trusted
inputs, as in the call census.

### Checking a proposed output file

With `--mir original.mir --candidate proposed.mir`, the Python driver
reconstructs the four permitted replacements and requires byte equality
of the entire proposed file, including unchanged records, before checking
the specialized AnTT declarations. The [offline Clang probe](../M6-lookup/#offline-hints-from-c)
exercises this mode. The byte comparison and extraction remain trusted.
