# Matching verdict rows to retained proof inputs

The [native validator](../M7-validate/native.py) uses this join to check
every function and declaration in a verdict, including those outside its
machine-code examples. The retained files come from the same build. No
source files, object command lines or compiler reruns are needed for this
part of the check.

## Inputs

[retained.py](retained.py) follows the crate rows of `objects.tsv`.
Like [rattle-prove](../../prove/rattle-prove), it uses `.typing` for a
regular crate and `.theorem` when the typing file contains the sliced
crate success marker `passed\n`. The files can reside in the original
proof cache. Keep those paths available.

The reader checks the compiler version against the object header and
decodes the [proof prefix](../../../compiler/cli/rattle/src/proofs.rt)
through the last [Theorem.mir](../../../compiler/proving/prover/src/theorem.rt).
It skips the input and claim tables, checks each layer name and lower
ordinal, and reads each [Unit](../../../compiler/backend/codegen/src/unit.rt)
from its two counted streams. It excludes the interface tail using the
footer length. The linked order reverses the concatenated lower and
upper layers. Each result contains the source path, byte offset and
exact unit bytes. The reader maps the large files read-only.

## Checked relation

`replay.stage(src, proof_dir, verdict, groups, units=units)` writes
`Validate.ReplayScan` and `Validate.Replay`. The optional `units` is
a snapshot from `replay.load(proof_dir)`. The caller provides the same
group expression it checked with [Directory](../M7-validate/Directory.antt).

```text
pub proved-replay : backed groups ≡ true
proved-replay = backed-ok verified-index
```

* `verified-index` establishes the complete verdict directory and distinct
  IDs. `lookup-covers` requires the proposed filter to accept every such ID.
* The [packed scan](../M7-grammar/Source.antt) checks block sizes, canonical
  counts and record sizes, and consumes both streams to their exact
  endpoints. [RecordSize](RecordSize.antt) accepts a one-byte label length
  below 255. Larger lengths use a 255 marker and a little-endian u32. The proof recomputes the boundaries and filter hits.
* [ReplayScan](ReplayScan.antt) compares each retained record with its full
  byte span in the verdict pages, including the ID, label, length and body.
  It preserves the layer, stream kind and order. Spans can cross pages.
  A second occurrence of an indexed ID would require a second matching
  directory row. This also covers generated items whose display labels
  differ from source paths.

The result is conditional on faithful file selection, prefix decoding and
serialization of the packed units and verdict pages. Python checks
duplicate IDs even for excluded rows. AnTT proves uniqueness for the
indexed IDs. The remaining proof metadata, logic stamp and interface
contents are left to the upstream proof driver. This relation alone
cannot authenticate an input or verify all emitted machine code.
The validator separately checks the verdict checksums. The current
domain inherits the empty-hints restriction of the directory and excludes
assembly or foreign tables in lower layers.

## Tests

Use a retained `--work` project from M7-validate for its absolute AnTT
mounts and Directory module. The focused test uses a temporary project.
The optional mutations expect the M7-validate entry fixture.

```sh
python3 -B test_retained.py
ANTT=/path/to/antt python3 -B check_labels.py /path/to/project
ANTT=/path/to/antt python3 -B check_replay.py /path/to/project \
  /path/to/entry.build/prove/entry.mir --mutations
```

Three builds checked 340, 347 and 373 indexed rows across 15, 15 and
17 layers respectively. The negative tests change the staged input after
the parser has run. They cover the body, identity, label, count encoding,
a duplicate ID hidden in a filtered dependency and an omitted lookup key.

The label test uses synthetic records and the real directory, checksum
and replay modules. It checks 254-, 255-, 256- and 3119-byte names, a
255 marker at the end of a page, a 4097-byte unaligned body and a
2048-byte declaration body. The function-map proof checks that an
arbitrary decoder receives all 4097 bytes on lookup by ID. Both directory
and packed readers reject a
redundant five-byte encoding of 254. Replay also rejects a changed
length and a changed final payload byte after recomputing the outer
checksum. The payloads in this test are opaque bytes.
