# M7.8 · Closing a direct call in the Rattle machine

Run `ANTT=/path/to/antt python3 -B check.py` here. The checker uses one
thread and a fresh project, checks 40 declarations from source, and requires
11 deliberately changed proofs to fail. It compares the two IDs in the
example with the packed fixture and the independent ItemId calculation
from [M7-mir-step](../M7-mir-step/boundary.py). No compiler build is needed.

[Lib.antt](src/Lib.antt) composes [M7-denotation](../M7-denotation/) with
the upstream [program](../../../logic/semantics/denotation/src/Program.antt),
[thread](../../../logic/semantics/machine/src/Thread.antt) and
[machine](../../../logic/semantics/machine/src/Machine.antt) relations.

* `main-enter` and `leaf-enter` normalize the program's actual lookup,
  instantiation, local layout checks, result check and frame reservation
  for the two non-generic functions. Neither needs a table reservation.
* `from-call` takes a checked `OneCall` at the program's context. The
  witness schedules thread 0, enters main, reserves its frame, enters
  the library, reserves the second frame, returns through the saved
  continuation, returns to the initial caller and halts. Its seven steps
  preserve the initial world and yield an empty event trace.
* `from-fault` takes a checked `FaultCall`. A strict arithmetic failure
  reaches a fault node after the second reservation, before either return.
* `success` and `arithmetic-fault` construct those premises from the
  strict byte operator for both addition and subtraction. Each operand is
  below 256. The successful case takes the actual value given by
  `int_binary`. The failure case requires its result to be absent.

For an arbitrary program, supply the two relevant lookups and
`initial_memory p placement ≡ done m`. Unrelated functions, statics,
target and foreign code remain arbitrary. For a concrete closed program,
`table` and `lookup` resolve distinct IDs, with no statics or foreign
implementation. The examples instantiate the recorded main and next IDs
for 41 + 1, then exercise the separate failure cases 255 + 1 and 0 − 1.

## What the result says

The conclusion uses the upstream existential `MayEnd` with the entry
invocation, outcome and empty trace. It does not imply determinism, fairness
or termination of every run. Both reservation sites in `Route` also permit
stack exhaustion. `Endings` witnesses the second such alternative along
with the ordinary result or arithmetic fault. The machine leaves the exact
stack budget to the backend. An arithmetic fault in this semantics does
not prescribe a particular CPU trap.

## Lookup in the full MIR bundle

Run `ANTT=/path/to/antt python3 -B check_lookup.py --mir /path/to/p.mir`
on a proof driver's whole-program file with a 58-byte direct u8 caller.
Without `--mir`, the checker uses the two-record test fixture. It uses
the same [directory](../M7-validate/Directory.antt) and byte pages as the
translation validator.

[Lookup.antt](Lookup.antt) defines `bundle decode base groups`. This
replaces the program's function map with a scan of *all* function streams.
It preserves the base declarations, statics, foreign implementation and
system calls. A missing ID yields no function. Only the matching function
is decoded. The declaration streams participate in the global ID check,
but never supply a function body.

The `indexed` induction proves that any function member of a directory
with distinct IDs is found at its own position. A later match excludes
an earlier match because the earlier ID must be absent from the remaining
records. The `resolved` lemma combines this with directory completeness,
the caller or callee ID, and a grammar equality for that body. Neither
the number of units nor either byte position is fixed by the theorem.

The standalone check instantiates the lookup with the entry ID at
offset 4 and the direct target read at offset 30 of the caller. It
keeps the decoder symbolic and checks the two exact bodies selected.
Negative controls change the entry ID and direct target, duplicate a
function ID and, when present, use that ID for a declaration. AnTT sees
the edited bytes with the original directory proposal.

Parsing each selected body, checking checksums and linking the result
to a particular image are separate obligations. In the native validator,
instantiate `decode` with the [native grammar](../M7-denotation/Decoded.antt)
and supply the corresponding parser equalities. The checker does not
assume that a host-language ID map proves either lookup. It still assumes
that Python read the intended input file and supplied its bytes faithfully.

## What initializes memory

Run `ANTT=/path/to/antt python3 -B check_loading.py --mir path/to/entry.mir`
on a whole-program verdict containing at least two static declarations.
The checker reuses the complete directory proof, including the declaration
streams. [Inventory.antt](Inventory.antt) reads ordered outer IDs and tags
from the byte pages. For tag 3 it also requires a matching inner ID and
the final writable byte. The checker rejects a changed tag, inner ID,
write flag, swapped static order and an attempt to clear all statics.

The retained direct-call verdict (347 records) has 31 types, three impls,
three thread locals and **13 statics**. These include the default allocator
and twelve heap records. The classification follows
[Grammar.declaration](../../../compiler/mir/specs/Internal/Grammar.antt).
The upstream [code_of](../../../compiler/backend/codegen/specs/Program.antt)
selects statics in declaration order. The generic
[link](../../../logic/guarantees/src/Crates.antt) combines per-crate lists.
Other declarations still matter for interpreting the static values.

[Loading.antt](Loading.antt) proves that replacing the function map
preserves the entire result of `initial_memory` at every placement.
`transfer p q ds ss load` transports
[LoadsAlone](../../../logic/guarantees/src/Verified.antt) given equal
declarations and ordered statics. The generated `reloaded` specializes it
to the actual verdict directory and any body decoder. Given an upstream
`IsVerified` witness for the matching linked program, its `.loads`
field supplies this premise. `from-loaded` and `from-loaded-fault` use
the witness to obtain the same possible machine endings as the explicit
initial-memory theorems.

The inventory checks record framing and selected fields. It leaves the
full type and constant decoding, equality to the base program's declarations
and statics, and existence of a valid placement open. The two passes of
[initial_memory](../../../logic/semantics/machine/src/Statics.antt) must
still succeed for these data. A signed Mach-O and a MIR verdict alone do
not supply an upstream `IsVerified` witness.

## Decode and initialize the actual static values

The native extension discharges the preceding load premise for a concrete
MIR verdict. Run from this directory with a fresh work path and the same
checked logic and standard library inputs as [M7-validate](../M7-validate).

```sh
python3 -B check_statics.py --compiler "$RATTLE" --logic "$LOGIC" --std "$STD" \
    --work "$TMPDIR/native-statics-$$" --mir "$PROOF_DIR/entry.mir" --mutation
```

* [NativeStatics.antt](NativeStatics.antt) checks the whole directory and
  visits every declaration in unit order. The upstream parser
  `Grammar.declaration` determines which entries are statics.
  `Items.static_of` and `Constants.constants_of` determine their terms,
  types, nested aggregate and repeat initializers, and writable flags.
  `decoded` compares the entire ordered list with explicit syntax trees
  proposed by [native_statics.py](native_statics.py). Unsupported forms
  are outside this generator's scope. The mutation changes a scalar
  inside the proposed tree while leaving the MIR and decoder intact.
* [NativeLoad.antt](NativeLoad.antt) checks empty top-level parser
  remainders and collects the type definitions, impls and thread locals
  under their wire IDs. It uses the upstream `link` on the flattened
  declaration list with the verdict's maximum type depth. The directory
  still checks the original unit boundaries. No function or system call
  is needed for static initialization.
* `fits` establishes the upstream
  [can_load](../../../logic/contracts/src/Proofs/Loading.antt) test for
  every placement. It checks the initial values and succeeds at both
  passes of `initial_memory` with the upstream packed placement.
  `loaded : LoadsAlone program` transports this witness to the list
  produced by the parser. For a function map supplied by `bundle`, the
  same witness applies by definitional equality.

The explicit model uses little-endian 64-bit pointers aligned to 8 bytes,
maximum integer alignment 16 and a 16 KiB page. The existential placement
packs blocks from address 1 with alignment. It establishes initializability
in the upstream abstract machine. Correspondence with actual Darwin
virtual addresses, function bodies, external calls and general target
support are separate obligations. This checks the parser's semantics,
without claiming canonical re-encoding of arbitrary malformed input.

## The contract program and the indexed program

`ANTT=/path/to/antt python3 -B check_order.py` checks
[LinkOrder.antt](LinkOrder.antt) independently of the MIR fixture. For
any valid target, compilation limits and list of crate code, a standalone
[RattleContracts.Program.program_of](../../../logic/contracts/src/Program.antt)
equals the [RattleGuarantees.Crates.link](../../../logic/guarantees/src/Crates.antt)
program. The conversion keeps the executable tables and supplies empty
contract metadata. Both lookup algorithms choose the first matching
entry, even in an abstract input with duplicate IDs. The concrete
directory check separately requires unique IDs. Negative tests reverse
entries, reverse units and drop statics.

The native check also stages these two modules.

* [NativePlatform.antt](NativePlatform.antt) proves target validity and
  checks the verdict header using the compiler's
  [CompilationConfig format](../../../compiler/encoding/specs/Formats/ConfigCompilationConfig.antt).
  Reconstructing the declaration tables per unit gives the same program
  as flattening their positions in order. Any replacement functions,
  system calls and foreign bodies preserve the load witness.
* [NativeBundle.antt](NativeBundle.antt) adds each unit's actual function
  positions. For any body decoder, `same decode` equates the whole
  contract program `linked decode` with `bundle decode program groups`.
  `initialized decode` supplies its initial memory. Passing the upstream
  function decoder retains the separate obligations on the behavior
  of any reachable function.

The model is the existing 64-bit data layout with the page size set to
16384, matching [MACOS_PAGE_BYTES](../../../compiler/backend/link/src/section.rt)
and [PAGE](../../../compiler/backend/link/src/macho/executable.rt).
The contract program uses the standalone platform's empty system call
map and `no_foreign_code`. The compiler's older
[codegen program_of](../../../compiler/backend/codegen/specs/Program.antt)
fixes x86-64 and Linux calls. The theorem here uses the target-parametric
contract semantics. Darwin services, the truth of runtime capability
flags and the correctness of the native loader remain external.
