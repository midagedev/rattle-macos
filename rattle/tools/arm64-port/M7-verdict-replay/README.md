# Replay the final Rattle verdict

This optional check runs the original native compiler's `verdict --mir`
step again from retained proof inputs. It supports the direct u8 programs
accepted by [M7-verdict-link](../M7-verdict-link/README.md).

```sh
ANTT=/path/to/antt python3 -B replay_verdict.py path/to/p.build/prove/p.mir \
  --compiler /path/to/rattle-aarch64-macos --report replay.json
```

Use the compiler that produced the build. Supply `--logic /path/to/logic-...`
if the proof directory lacks a unique `validation-inputs.*` file. Use
`--other /path/to/another/p.mir` for five negative checks, including
substitution of an actual stale Program with the same main ID. The report
path must be new. The CLI runs one native checker thread at reduced priority.

## What gets checked

1. Reconstruct the dependency-first input list from `objects.tsv` and
   [M7-replay](../M7-replay/retained.py). Use the retained theorem for a
   sliced crate and its typing file otherwise. Check the selected quotation
   and contract bindings in the original build. Recompute the driver's
   source manifest for the logic libraries.
2. Run the [verdict command](../../../compiler/cli/rattle/src/proofs.rt)
   for the retained main crate and depth, targeting aarch64-macos. A new
   private temporary directory contains the output and writable AnTT cache.
   [check_program](../../../compiler/proving/prover/src/verdict.rt) checks
   the generated quotations and Program theorem. No existing verdict modules
   are provided to this step. The prior checked logic is a
   [read-only input](../../../compiler/antt-facade/src/project.rs).
3. Compare the entire MIR file, every generated module's name, seal and bytes,
   and the selected body and contract dependency tags. Check the original
   evidence again and reject changed compiler, logic or theorem inputs.
   The JSON report includes digests of these inputs, the MIR, Program, and
   the sorted mapping from generated module names to SHA-256 digests.

Python callers use `verify(verdict, compiler, logic, checker, work, units=units)`.
The optional units are the records from `retained.load(verdict.parent)`.
The function returns the report and removes its private temporary directory.
It leaves retained caches and proof inputs in place.

## Limits

This is a final-step replay on a stable local filesystem. It trusts the
compiler, checker, installed logic and earlier crate interfaces embedded in
the retained inputs. It does not rebuild the standard library or rerun every
per-crate proof from source. The original upstream claim uses x86-64 Linux
semantics. macOS linking, code signing and executable validation are separate
checks. The digest report records local observations and carries no identity
or remote attestation guarantee. Default no-axiom, no-assembly fixtures are
the supported scope. Builds requiring other flags can fail closed.
