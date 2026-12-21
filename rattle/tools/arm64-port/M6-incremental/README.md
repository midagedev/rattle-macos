# How much MIR changes after a one-function edit?

The native driver client keeps one incremental session and one in-memory
`lib.rt` path per fixture. It calls `Session::check` and enumerates each
executed `Key::Mir` batch and every function in its `Session::mir` unit.
The batch key alone would miss its neighbors. These are front-end query
counts for simple independent integer functions. They do not measure
individual pass operations, backend work, proof reuse or saved time.

Run from `tools/arm64-port` using a trusted retained native release work
directory, the matching selfbuild store and a separate scratch directory.
The client reuses the bootstrap, cached dependency objects and native
link settings in `cc.cmd`. Only the probe crate is compiled. At runtime it
reads core to construct the interface before measuring the sample.

```sh
python3 -B M6-incremental/test.py
python3 -B M6-incremental/build.py "$release" "$cache/store" "$scratch"
python3 -B M6-incremental/check.py "$scratch/probe" "$release/tree/rattle/library/core/src/lib.rt"
```

The identical reload has `is_edited() == false`. `Session::executed()`
reports queries since the last edit, so the probe checks that this history
persists and excludes it from fresh counts. Appending a comment creates an
actual edit without changing an item. Then the fixture changes a single XOR
literal in the middle function and finally restores the original source.
The checker requires the exact cold owner group on both body edits.

The incremental driver chooses a size from the initial item count divided
by 256, clamped to 1–128. Item IDs decide where groups start, so individual
sizes vary. See [batch.rt](../../../compiler/driver/src/batch.rt),
[front.rt](../../../compiler/driver/src/front.rt) and
[session.rt](../../../compiler/driver/src/session.rt).

Observed on Apple Silicon with the retained M6-native release tree. Each
entry gives executed MIR batches / functions in those batches.

| Functions | Cold | Comment | Body edit | Restore | Edited batch |
| ---: | ---: | ---: | ---: | ---: | --- |
| 64 | 64 / 64 | 0 / 0 | 1 / 1 | 1 / 1 | f32 |
| 1,024 | 257 / 1,024 | 0 / 0 | 1 / 4 | 1 / 4 | f511–f514 |

The regression checks membership against the observed cold partition
instead of pinning item hashes. Changes to batch placement may require
choosing another target if f512 becomes a singleton. The mutation test
rejects missing functions, stale edit flags, lost history, unexpected
comment work, incorrect owners, missed edits and whole-crate rechecks.

## Dependency invalidation

One native process builds the core interface once and shares it across the
three independent incremental sessions. The third session starts with a
callee, a caller and an unrelated function in three singleton batches.
The probe records the numeric batch ID even if a failed query emits no MIR.
The checker learns the IDs from the cold build and checks all five revisions.

| Revision | Executed MIR batches | Observed outcome |
| --- | --- | --- |
| Initial | All three | All accepted |
| Change XOR literal in callee | Callee | Caller reused |
| Change callee parameter from u64 to u32 | Callee and caller | Caller rejected with a type mismatch at its argument, no caller MIR |
| Change caller parameter to u32 | Caller | Repaired caller accepted |
| Restore initial source | Callee and caller | Both accepted |

No edit rechecked the unrelated function. Negative controls reject a missing
or mislocated diagnostic, stale MIR, missing invalidation, unnecessary
rechecks and failed recovery. This exercises an ordinary direct call inside
one crate. Generic specializations, inlining and cross-crate invalidation
require separate tests.
