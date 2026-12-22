# Replay the final Rattle verdict

This optional check runs the original native compiler's `verdict --mir`
step again from retained proof inputs. The default profile requires the direct u8 programs
accepted by [M7-verdict-link](../M7-verdict-link/README.md). The inventory
profile also covers whole-crate and leaf checks with a different entry body.

```sh
ANTT=/path/to/antt python3 -B replay_verdict.py path/to/p.build/prove/p.mir \
  --compiler /path/to/rattle-aarch64-macos --report replay.json
```

Use the compiler that produced the build. Supply `--logic /path/to/logic-...`
if the proof directory lacks a unique `validation-inputs.*` file. Use
`--other /path/to/another/p.mir` for five negative checks, including
substitution of an actual stale Program with the same main ID. The report
path must be new. The CLI runs one native checker thread at reduced priority.

## Whole-crate or leaf-only checks

Pass `--inventory` or call `verify_inventory` with the same arguments as
`verify`. This opt-in mode checks the full upstream theorem statement, layers,
generated modules and retained MIR without inferring entry semantics. A failed
strict check cannot silently fall back to inventory mode. The checks include

* The ordered quoted code table references in the exact upstream statement.
* Every function ordinal in each quoted layer, including split modules.
* Program's recorded interface, body and scope dependencies on generated
  modules and the named contract modules of unsliced crates. Matching the
  recorded body tags does not interpret the postconditions.
* Whole-file digests of earlier checked logic and proof inputs, including
  sliced standard library theorems. The validator skips independent expansion
  of individual standard library contract modules.

Inventory reports identify their mode and give the checked body count,
digest of matching body tags, function count and names of contract bodies
read during checking. For the retained six-library matrix, run

```sh
python3 -B test_inventory.py /path/to/sample.build/prove/sample.mir
```

The matrix has 367 quoted functions and 79 direct contract body reads
(78 library functions and the main contract). The test rejects stale
quotation and contract dependencies, missing evidence, and an unsupported
entry in strict mode. It also checks that a report becomes visible only
after a complete write, with exclusive creation.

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
   and the body and contract dependency tags for the requested profile. Check the original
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
