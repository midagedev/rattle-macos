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
