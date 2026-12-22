# Complete native MIR frames

[Parsed.antt](Parsed.antt) checks both record streams in the native
validator's `VLib.groups`. It uses the upstream
[function grammar](../../../compiler/mir/specs/Internal/Grammar.antt)
and [parser](../../../compiler/mir/specs/Internal/Parser.antt) with
the compiler-generated MIR types.

After staging `Probe`, `VLib` and `VDirectory` in the MIR contracts check,
add `modules["VParsed"] = parse_all.render(data)`, where `data` is the
same verdict used for the directory. The Python reader proposes function
offsets for the proof terms. AnTT derives the required sequence again
from each function and declaration stream in the checked directory.

* `Whole` requires both an empty remainder and the same MIR value with
  any suffix appended. In the second parse that suffix must remain intact.
  `meaning` links this value to `Probe.decoded` using the upstream
  [function_of](../../../compiler/mir/specs/Items.antt).
* `Lists` applies the upstream `IsWhole` predicate to the term, parameter,
  variable and top-level statement lists. It checks that the declared
  element count consumes the exact list payload with any suffix preserved.
* `all-parsed` combines the checked directory with these witnesses at all
  function positions. The selected machine-code proofs still have to
  establish the expected syntax and execution behavior.
* [Declarations.antt](Declarations.antt) uses the upstream declaration
  parser. `all-declarations` requires a recognized outer tag, no remainder
  and the same declaration value under every suffix. This covers the
  outer frame only. Unlike the function proofs it has no independent
  list checks.

## Scope of the typed framing proof

The parser is total. Empty input can yield default values. These checks
establish framing, assuming the upstream producer's validation of the
payload. They do not establish canonical tag or integer encodings inside
the payload, validate every recursively nested list, type-check the decoded
syntax or establish machine behavior for unselected functions.

[Controls.antt](Controls.antt) records the behavior of the parser on
the 58-byte `Probe.caller`. The trailing control leaves an extra byte.
Truncation produces an empty remainder but consumes the first byte of a
suffix. Reducing the statement count hides three bytes from the outer
framing test. A defaulted integer-type tag and a redundant encoding of
zero both parse as the original input. The declaration controls check
a complete and truncated thread-local record. They also show that
the unguarded parser treats tag 4 as tag 0.

## Inspecting a retained run

After a successful native contracts check, run the following with `ANTT`
pointing at the checker.

```sh
python3 -B check_parses.py /path/to/native/work /path/to/entry.mir
```

The script compares the staged verdict pages and generated proof source
with this input, and checks the names of sealed declarations in the
compiled module. It relies on the original contracts check and the
integrity of the retained files. The Apple Silicon entry fixture yielded
297 function witnesses covering 66,976 payload bytes, 50 declaration
witnesses and eight controls.

## Strict recursive shapes

Run the independent check with the retained portable validator project
for this verdict. The project must contain its original absolute mounts,
page data, directory and proposed groups. Use the second command for
the 347-row entry regression fixture.

```sh
python3 -B canonical.py /path/to/validator/project /path/to/entry.mir
python3 -B check_canonical.py /path/to/validator/project /path/to/entry.mir
```

`canonical.verify(project, data, work, checker)` takes the same project,
the exact verdict bytes, an existing work directory and an AnTT executable.
It creates a fresh `work/canonical/`, checks all modules without a cache
and requires a positive admission count with no refusals or holes for each.
It checks for changed files before writing `manifest.json`. The returned
counts and digests cover the verdict, local sources and project config.
The digest includes absolute mount paths. It does not hash the contents
of mounted dependencies or authenticate a prior run. The helper assumes
a trusted portable validator project and a trusted checker.

[canonical.py](canonical.py) stages the upstream MIR parser, variant
tables and recursive soundness test in a temporary project. Four guarded
changes to [Shape](../../../compiler/mir/specs/Internal/Shape.antt)
require minimal compact u32 encodings, boolean bytes 0 or 1, minimal
u128 widths and an empty suffix at the end of **each** counted list.
These rules follow [Pack::write](../../../compiler/mir/src/pack.rt).
Unrecognized variants fail the upstream shape test. AnTT checks each
row and both entire position lists against the verified directory.
The controls in [Canonical.antt](Canonical.antt) include the 254/255/256
boundary, invalid tags, truncation, trailing bytes and a reduced argument
count inside a call.

The 347-row entry, 340-row call and 373-row pairs fixtures passed.
Replacing the entry caller's integer type tag with 255 and recomputing
the file checksum failed at `strict-14`. The checker trusts source staging,
the validator mounts and Python's file checksum check. This separate
result concerns wire encodings only. The shape test uses the upstream
variant tables. Agreement of those tables with the type-producing
grammar is assumed. A counted system call name is a byte string here.
Its spelling and availability on Darwin are outside the shape proof. It does not establish type safety
or a universal inverse theorem for the writer. Encoding a packed item
via [packed.rt](../../../compiler/mir/src/packed.rt) copies its stored
bytes and would preserve redundant encodings.
