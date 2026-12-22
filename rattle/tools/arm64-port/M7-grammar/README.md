# Check the generated MIR grammar on Apple Silicon

This native contracts check connects a complete MIR verdict to the call in [M7-execution](../M7-execution). It needs a compatible native Rattle
compiler and an existing proved standard library from
[`rattle-prove`](../../prove/rattle-prove) on the same checkout.
Use a fresh work directory on a volume with room for the checked logic,
interfaces and contracts. Run from this directory with absolute paths.

```sh
python3 -B check.py --compiler "$RATTLE_BIN" \
  --logic "$CACHE/logic-$LOGIC_KEY" --std "$CACHE/crates/std-$STD_KEY" \
  --work "$TMPDIR/grammar-$$" --artifacts "$M7_PATH"
```

The logic directory must contain `sets`, `logic.hashes`, the generated call
table and `checked/`. The std directory's `std.object.words` must still name
its dependencies. The checker compares source hashes, copies the checked
logic privately and extends it with `compiler:front_logic`. It runs native
interface and contracts stages sequentially with one thread, using the
compiler crates from this checkout. It adds one module to a temporary copy
of the MIR spec root. Rattle generates `Rattle.mir.types` from the actual
MIR crate during contracts checking.

With `--artifacts`, [Verdict.antt](Verdict.antt) uses Rattle's native
`encoding.specs.Format` and `Primitives` to read the first eight units of the
first 1,024 bytes of `p.mir`. The entire file is represented as fixed pages,
with a possibly shorter final page. The wire, companion and replay checks come from
[M7-execution](../M7-execution). They compare all three small input crates
(app, mylib, global) and their object headers, check identities, paths and
the direct call target, and check the companion item shapes. The
`selected-bodies` proof ties the decoded records to the exact function bytes
used below. The Python [boundary check](../M7-mir-step/boundary.py) remains
an independent safeguard. Its two returned bodies are discarded.

The checker stages [Coverage.antt](../M7-execution/Coverage.antt) and
[Replay.antt](../M7-execution/Replay.antt) with native imports. AnTT checks
the proposed record groups for continuity, decodes each record in the
six large streams and compares their 331 complete records with the heap,
os and core replay inputs. The `covered` proof requires 340 distinct IDs
across all units. Record selection depends on both coverage and replay.

AnTT computes the start of units 11–13 from the end of unit 8, the empty
unit 9 and both unit 10 streams. It reads the name and payload sizes for the
Lease declaration from those same pages. The `lease-aligned` proof checks the
result against the coverage cursor and the 79-byte span used in this fixture.
Decoding the three units has to consume exactly that span.

`Grammar.function` locates the packed bodies. The `boundaries` proof
checks the function parsers leave no remainder, both lists contain two
statements and their decoded body lengths are 31 and 23 bytes. The two
`Reads` proofs consume those bodies exactly. They recover a direct call to
item `0xB9CAE8C7B1528F83` with U8 literal 41, a strict U8 addition of 1,
and both returns.

[execution_source.py](execution_source.py) checks all 33 instruction words
from the executable against the shared layout model. It stages the concrete
CPU and fetch definitions from [Run.antt](../M7-execution/Run.antt), their
branch and flag definitions, and the existing MIR projections and evaluator
from [Payload.antt](../M7-mir-step/Payload.antt). It renames the comparison
overflow predicate to avoid a collision with the trap bytes. The native
`typed-agreement` theorem rewrites with both typed parser results. It checks
that their literals equal the execution proof's projections, and that strict
MIR evaluation agrees with X6 after 30 instructions at the fixed initial
state. It also checks the return PC and restored SP, FP and LR. [Join.antt](Join.antt) composes this theorem with
`selected-bodies`, proving that evaluation from the replay-checked wire
decoder yields the returned X6 value.

Omitting `--artifacts` selects recorded MIR fixtures and skips the machine
proof. Use `--mutation` to require rejection of a wrong literal. With
artifacts this also tests a one-byte Lease offset error, substitution of a
replay declaration stream for functions, swapped wire records and a wrong
MOVZ immediate after the Python instruction comparison. Fixture mode also
tests a shortened statement frame.

Python reads files, proposes group sizes, filters the three large replay
crates by verdict ID and reads the Mach-O text section. The theorem checks
the selected replay streams. It assumes the file reads and extraction are
faithful. File checksums are checked by the Python boundary code. AnTT checks
the trailer layout and checksum length. This result
is specific to the checked payloads and the static byte-addressed fetch in
`Run.antt`. It leaves general input validity, implementation bodies, loader
mapping, rebasing, runtime and hardware outside this theorem.
