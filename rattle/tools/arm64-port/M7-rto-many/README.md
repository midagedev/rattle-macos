# From retained Rattle objects to a signed baseline text prefix

Run from tools/arm64-port on macOS with ANTT set to the verifier.

```sh
python3 -B M7-rto-many/check.py /path/to/sample --mutations
```

Keep the executable's adjacent `sample.build/prove` directory and the
objects.tsv paths intact. No compiler, linker or sign step is run.
Use a **new** directory for `--work` to retain the generated AnTT project.
One unsigned arithmetic leaf must be accepted by the ordinary validator
input reader. The larger caller need not fit its entry semantics.

`render(proof, data, binary, groups)` takes the proof directory and the
first three outputs of M7-validate's inputs. Stage the returned modules
alongside Validate.FetchSlide and the usual Validate modules. The top
theorems are Validate.ManyLayout.layout-ok and
`loaded z align fit` where the common slide is divisible by four and
the mapped segment fits in 64 bits.

## Scope

* The generator obtains object paths and order from the retained manifest.
  It proposes selected .thunk rows before _main, object block indices,
  instruction words, call indices and interfaces. AnTT checks each complete
  selected four-definition block against the original byte pages and
  verifies the directory lengths and matching checksum copies. The object
  byte readers and serializers are shared with M7-rto-call.
* Each selected MIR function must be a directory member with its derived
  name ID and a matching defined text symbol. IDs are distinct within this
  projection. The final ID is the verdict's entry ID. Strict order of
  (object, block) permits pruned groups between retained ones.
* The model places the first Recipe at the command end rounded to 16 KiB.
  Every batch reserves 16 bytes for Recipe, zero for Thunk and the
  Function size rounded to 16. The prefix must terminate exactly at the
  unique LC_MAIN entry and match _main. The signed Function bytes must
  match after fixing the stack-overflow B and every listed BL, including
  repeated calls. The model checks placeholder opcodes, ordered locations,
  displacement ranges, decoded destinations and zero padding.
* The slide theorem transports the complete fetched Function word lists
  and executable bounds for every row. It does not interpret the caller.

Trust includes input provenance, the manifest projection and byte staging,
the host signature check and the modeled RX loader. This does not derive
linker reachability, rehash RTO checksums, validate unused definitions,
compare the signed Recipe or dyld data, or prove semantic equivalence of
MIR and emitted instructions. The short import and relocation counts,
canonical baseline group, first overflow fixup at +20 and direct Branch26
calls within the projection restrict the accepted format. Five negative
controls alter a block, call target, directory size, placement and LC_MAIN.

## Optional integration

Call `inspect_profile(proof, data, binary, groups)` once before staging.
It returns `(None, names, file_count)` in the supported case. Names are in
placement order including the root. Include ManyObject0 through
ManyObject(file_count − 1), ManyModel, ManyLayout and FetchSlide.
A recognized unsupported shape gives `(reason, [], 0)`. The shorter
`limitation(...)` returns just the first field. Exceptions and attempted
proof failures must propagate. A supported result only determines which
obligations to check. It does not validate their truth.

Run `python3 -B M7-rto-many/profile_test.py /path/to/sample` to exercise
the structural boundary. It simulates altered bytes in memory. A different
fixup kind falls outside this profile, a truncated load-command table is
an error and a misaligned call fixup remains subject to the proof.

## Bind a leaf report

```sh
python3 -B M7-rto-many/check.py /path/to/sample --report /path/to/report.json
python3 -B M7-rto-many/check.py /path/to/sample --all-leaves --mutations
```

The first form reads the `functions` array from an M7-validate report. The
second derives the list from every supported non-root row in the prefix.
For programmatic staging, add `ManySelected` with source
`render_selected(names, functions)`, using the placement-ordered names from
`inspect_profile`. Only the requested leaves are projected, in report order.

`ManySelected.selected z align fit` gives both the complete Layout and
Selected z. Each `selected-0`, `selected-1`, ... projects an in-bounds row
from the *same* layout and loaded proof. It binds its path, MIR item and
payload offsets, symbol row, PC, and instruction count to the batch, then
shows both ordinary and slid fetches equal the relocated words from that
batch. The word count excludes the stored terminal zero. The generator
proposes it from the operation family and width. The proof checks the
length itself against the object and does not certify the report's type,
operator, verdict, or unrelated metadata. Use the independent per-leaf
semantics theorem for the same coordinates. Five additional negative
controls perturb the item, payload, PC, symbol row, and word count.
