# Finding repeated expressions across Rattle functions

Run from `tools/arm64-port` using a trusted, retained 17-crate compact assembler
build with its original compiler, source paths and cached interfaces. Choose a
fresh output directory. Extraction runs only the compiler's `mir` subcommand.

```sh
python3 -B M6-reuse/test.py
python3 -B M6-reuse/extract.py "$build" "$out"
python3 -B M6-reuse/check.py "$out"
python3 -B M6-reuse/check.py "$out" --unique
python3 -B M6-reuse/check.py "$out" --focus --unique
```

The manifest records input fingerprints and MIR hashes. It does not authenticate
the original build. The reader uses this checkout's MIR declarations, validates
envelope checksums and round-trips every packed function. This measures pre-O3
MIR including generic functions and compiler helpers, even when dead at link time.

## What matches

* Whole functions use packed bytes including signature and body, excluding
  the enclosing item ID and name. Local numbers stay fixed.
* Expression roots are scalar assignments or direct non-generic calls with
  2–12 operators after following same-block definitions and forwarding copies.
  Nested blocks start independently. Unsupported statements interrupt tracking,
  and witness bodies are skipped. External inputs get first-use slots preserving
  repeated inputs. Exact keys keep operand order, types, operation variants and
  literal bits. Call-bearing trees are counted separately because effects matter.
* Template modes replace literal bits, integer types or direct function IDs
  with first-use slots. Repeated values retain the same slot. These modes suggest
  potential parameterized lowering rules. They cannot authorize proof reuse,
  call elimination or machine code substitution.
* Every 128-bit SHA-256 prefix lookup checks full key bytes. Tests force a
  collision. Shared groups require at least two different function IDs.
  Shared occurrences count every member, including repeats in one function.
  `owner_reuses` counts distinct additional owners per group. Trees overlap,
  so these counts cannot estimate runtime savings. `--unique` first collapses
  identical packed functions.

## Retained workload

MIR compiler source ID `e125661b190cff1e`. The focused crates
(`assembler`, `arm64_encode`, `compact`) contain 407 functions, 395 distinct.
Deduplication would remove 931 of 105,884 packed bytes before index overhead.
Removing duplicate functions leaves all focused expression counts unchanged.
For example, `arm64_encode::imm::arith` and `split_arith` share a typed
subtree of at least three operators.

Across all 17 crates, 20,465 functions have 18,499 distinct payloads.
Repeated payloads account for 158,680 of 4,297,604 bytes (3.69%).
The following columns count distinct whole keys and shared expression
occurrences. Deep roots are a subset of call-free roots. No digest collisions
occurred.

| Key | Distinct functions | Call-free / 3,747 | Deep / 1,299 | With calls / 1,342 | Focus call-free / 135 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Exact | 18,499 | 1,778 | 355 | 402 | 37 |
| Literal slots | 17,833 | 2,090 | 402 | 469 | 75 |
| Integer type slots | 17,266 | 2,499 | 669 | 507 | 39 |
| Callee slots | 17,483 | 1,778 | 355 | 650 | 37 |
| All slots | 15,203 | 2,969 | 757 | 917 | 81 |

After collapsing duplicate functions across all crates, 1,764 of 3,735
call-free roots still match across distinct functions (365 exact groups,
1,113 additional owners). Of the 1,298 deeper roots, 353 still match
(121 groups). Literal slots bring the call-free count to 2,076 and all slots
to 2,957. The large difference between the focused and complete workloads
makes it important to measure application and library code separately.
