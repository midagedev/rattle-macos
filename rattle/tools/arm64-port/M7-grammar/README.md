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

### Filtering the original crate files

[Source.antt](Source.antt) checks the remaining six original replay inputs
(heap, os, core, access, alloc and std). The driver serializes each complete
file in fixed 256-byte little-endian blocks independently of the proposed
record boundaries. AnTT checks the block tree dimensions and final short
block against the byte count, compares each 58-byte header with the app
header and reads both record counts. It checks every proposed record length
from its name and payload sizes, requires contiguous streams and checks
the final empty foreign-name list and checksum extent. This fixture uses
one-byte name lengths and canonical one- or five-byte stream counts.

A proposed lookup tree speeds up the scan. [Certified.antt](Certified.antt)
requires the tree to accept every verdict ID. Any extra hit would have to
consume a matching verdict record, including all of its original bytes.
AnTT checks that the six scans consume exactly the proposed replay
streams, preserving order and function versus declaration kind. For
access, alloc and std the expected streams are empty. The execution proof
uses the selected bodies only after each of these checks succeeds. This
covers all 28,616 replay records in the tested build. It does not establish
semantic correctness of code excluded from this verdict.

### Typed functions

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

### Mach-O to CPU

[execution_source.py](execution_source.py) requires the executable to equal
the proof driver's output byte for byte. It supplies the entire file as
1,024-byte pages. [Machine.antt](Machine.antt) decodes the ARM64 executable
header, checks the load command sizes, locates the second segment and its
first section, and checks the names, permissions, alignment, file range
and VM range. The [M7-layout](../M7-layout) mapping theorem is instantiated
on these decoded fields. This check expects the fixture's command order
and `__TEXT,__text` layout.

AnTT derives the three code ranges from the section address and file
offset. The CPU and fetch definitions come from
[Run.antt](../M7-execution/Run.antt), with the comparison overflow predicate
renamed to avoid a collision with the trap bytes. `checked-sites` compares
all 33 expected instruction words to both the CPU fetch and an independent
RX-checked segment read at zero slide. The expected words come from the
shared trace model.

[Names.antt](Names.antt) takes the caller and callee names directly from
the two verdict records and appends the linker's `.thunk` suffix. The
[symbol-table proof](../M7-symbols/) reads the executable's load commands,
symbol table and string table. It requires exactly one match for each
function and for `_overflow`, with the correct code section and PC.
Python proposes row numbers. AnTT checks each one against the names and
addresses used by the trace. This path does not invoke `nm`.

The `typed-agreement` theorem rewrites with both typed parser results.
It checks that their literals equal the [Payload.antt](../M7-mir-step/Payload.antt)
projections and that strict MIR evaluation agrees with X6 after 30
instructions at the fixed initial state. It checks the return PC and
restored SP, FP and LR. [Join.antt](Join.antt) combines this result with
`selected-bodies` and `machine-return`. A failed image or instruction check
would make the machine result empty. The `named-agreement` theorem also
requires all three symbol certificates.

### Scope and negative checks

Omitting `--artifacts` selects recorded MIR fixtures and skips the machine
proof. Use `--mutation` to require rejection of a wrong literal. With
artifacts it changes each of the three symbol addresses by four bytes
while leaving the code intact. It also tests a missing lookup key, a hidden duplicate in alloc,
a changed heap body, a one-byte Lease offset error, substitution of a
replay declaration stream for functions and swapped wire records. Two
more cases flip a stored checksum byte in access and the verdict. The last
three mutations alter the executable pages directly, changing the initial
RX permission, the section offset or the MOVZ immediate. Fixture mode
also tests a shortened statement frame.

The theorem assumes Python reads and serializes the actual inputs faithfully.
AnTT checks 29 stored checksums, three per replay file plus the nested
hint and outer verdict. The three short files use upstream `hash_of`
directly. For the larger files and verdict, [FileIntegrity](FileIntegrity.antt)
uses upstream `mix` with indexed reads. For every byte list and position,
`same-word` proves that eight zero-default byte lookups agree with
`read_le`. The `byte-value` theorem then recovers `hash_of` for that byte
reader without a read-agreement premise.

For these concrete files the certificate also requires agreement at every
word used, including the final padded block and the stored checksum. It
checks packed reads against individual bytes from the 256-byte blocks.
AnTT computes the batch count and final length. Python only splits the
proof into reductions of at most 16,384 words each. Aligned verdict words
are compared with `read_le` on the corresponding 1024-byte page suffix.
The reference reader advances eight bytes at a time, reloads at page
boundaries and truncates the final partial word at the payload end. The nested one-byte hint and both stored
verdict checksums use individual page bytes. This bridge checks the
supplied inputs. It relies on faithful serialization of the source blocks
and pages and does not prove a generic flattening theorem for arbitrary
trees. Python independently checks the checksums and verifies global ID
uniqueness even outside the verdict. The theorem covers these specific inputs, addresses
and initial state. It leaves the compiler implementation, loader behavior,
rebasing, signature enforcement, runtime and hardware outside this result.

### Short-tail regression

Run `python3 -B check_tails.py /path/to/project` on a retained
[`M7-validate`](../M7-validate/) `--work` project, with `ANTT` pointing to the
checker. The test stages a temporary project. For lengths 0 through 64,
[Tails.antt](Tails.antt) compares the result with upstream `hash_of` and
requires rejection of a reader that always consumes eight nonzero bytes.
