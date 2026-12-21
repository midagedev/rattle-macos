# Reusing proofs after a contract edit

Run on Apple Silicon with a native compiler matching the source tree
and Homebrew Bash. From the inner `rattle/` directory run

```sh
RATTLE_BIN=/absolute/path/to/rattle python3 -B tools/arm64-port/M7-proof-edit/check.py
```

The script uses one thread, a temporary work directory and a private logic
cache. A cold run checks the logic first. `RATTLE_PROVE_SOURCE` can select
another matching inner source tree. No compiler rebuild is required.

[The development suite](../../../tests/rattle-mac/development/proof.py)
already checks caller rejection, incorrect proof terms and false
postconditions. This regression measures **which crates run again**.
It places the M4.3 caller and library in separate source roots, plus an
independent sibling with its own proof. For loose source files in one
directory the proof driver hashes every nearby Rattle and Rust source
recursively, so a single edit could dirty all three roots.

Only the upper bound in the postcondition changes. The body stays
`n + 1`, the input requirement stays `n < 42`, and the proof terms and
caller stay fixed. Each full pass runs interface, contracts, theorem and
typing. A hit requires the driver's cache message and unchanged inode,
mtime and content digest for the completion marker and three proof files.

| Bound on result | Independent sibling | Library | Caller |
| --- | --- | --- | --- |
| ≤ 42 | Full | Full | Full |
| ≤ 42 unchanged | Hit | Hit | Hit |
| ≤ 43 | Hit | Full | Full |
| ≤ 41 | Hit | Theorem rejected | Unreached |
| ≤ 43 restored | Hit | Full | Hit |

The weakened contract still invalidates the caller through the dependency
key. At 41 the old library success marker and typing output must be gone.
For input 41 the actual result is 42. The earlier caller artifacts remain
on disk but the failed run stops before the caller. They become reusable
when the previous valid dependency key returns. Treat a successful driver
exit as essential even when a caller marker exists.

This measures crate-level reuse in `rattle-prove --prove-only`. It makes
no claim about reusing individual proof obligations, validating cached
artifacts from untrusted sources, a final verdict or native machine code.
