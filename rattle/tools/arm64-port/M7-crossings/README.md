# M7.5 / M7.6 · Shared imports and thread cleanup

Run `ANTT=/path/to/antt python3 -B check.py`. Add `--rust` to test the
staged loops with a Rust compiler supporting let chains in edition 2024.
Neither command builds Rattle.

[mac_roots](../M6-native/enable.py) starts with main, named entries and
all statics for the first search. A named entry or any reached crossing
enables the hosted path. Only this path adds all ThreadEnd functions,
searches again and prunes crossing metadata. With no crossings or with
no hosted root the code returns early and leaves the metadata intact.

## Invariants

For each Import or ShimImport with an external symbol, the second search
classifies its function as live or dead. Insert **both** the external ID
and the adapter ID in the corresponding set. These sets can overlap.
For any ID already in the foreign list, [exact](src/Lib.antt) proves

```
!dropped[id] || kept[id]  =  !mentioned[id] || kept[id]
```

Thus unrelated metadata survives. A mentioned ID disappears exactly
when all matching wrappers are dead. One live wrapper suffices in any
order. A dead wrapper's private adapter can disappear while its shared
external symbol survives. The proof concerns membership, without a
uniqueness or ordering assumption on the lists.

For [reached_in](../../../compiler/backend/bodies/src/bodies.rt), every
seed and every successor of a visited node must remain visited or pending.
`begin-search`, `skip-seen` and `expand` establish and preserve this
invariant, including duplicate work and cycles. Empty pending implies
closure. `final-import` follows any finite path from a ThreadEnd root
and proves both IDs retained. `cleanup-only` explicitly allows the first
search to miss this wrapper.

## Integration and limits

The Python check reads patch literals without executing the staging
script. It checks ordered source fragments and runs the proof plus
11 negative controls. The optional [harness](harness.rs) compiles the
actual entry test, second-pass logic, metadata removal and worklist
loop against small stand-ins. It checks 32 dependency configurations
in both crossing orders, including two crates, a static dependency, an
export, a cycle, cleanup-only reachability and unused imports. Four
loop mutations must trip assertions.

The formal model assumes correct crossing decoding, consistent symbol
and adapter IDs, accurate summary edges, and a completed search that
pushes all successors. It allows extra reachability and proves safety
relative to the resulting live set. It does not prove minimality,
termination of the compiler, or correct Darwin thread destruction.
The harness supplies synthetic IDs, edges and static declarations. It
tests the connection to the staged code without validating those inputs.
A live reference sharing a dropped ID must be represented by a live
crossing for the retention rule to protect it.
