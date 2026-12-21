# Upstream baseline results on Apple Silicon

These [per-declaration results](results.tsv) come from the native guard
compiler on macOS 26.7.2 (25G332), arm64. The compiler SHA-256 is
`4017de8aedfd82627b5d2c9a09979bc064b93b16371e693cc50dec334b3ffbcb`.
The input is the original upstream test tree at `3237c1496`. The local
port checkout started at `a47d6d243`. Other port work continued during
the run. See [the runner](README.md) for the scope and reproduction steps.
This is a snapshot across test groups. Unfinished groups contribute
only their completed cases. A row counts BUILD declaration sites, including
one site for each comprehension.

| Suite | Pass | Fail | Skip | Unrun |
| --- | ---: | ---: | ---: | ---: |
| alignment | 0 | 0 | 1 | 0 |
| arrays | 14 | 1 | 0 | 0 |
| buffer_lists | 3 | 0 | 0 | 0 |
| config | 1 | 0 | 0 | 14 |
| deep | 0 | 0 | 1 | 0 |
| dialect | 31 | 0 | 0 | 122 |
| errors | 0 | 0 | 0 | 1 |
| expansion | 0 | 0 | 0 | 1 |
| ffi | 0 | 0 | 0 | 33 |
| files | 6 | 0 | 0 | 0 |
| first_programs | 13 | 0 | 0 | 13 |
| generate | 0 | 0 | 0 | 0 |
| language | 31 | 0 | 0 | 136 |
| library | 21 | 1 | 0 | 256 |
| main | 0 | 0 | 0 | 1 |
| outside | 0 | 0 | 0 | 0 |
| panic | 0 | 0 | 0 | 1 |
| programs | 18 | 3 | 4 | 102 |
| prover | 0 | 0 | 0 | 30 |
| random | 0 | 0 | 0 | 1 |
| rules | 0 | 0 | 0 | 4 |
| runner | 0 | 0 | 0 | 7 |
| unproved | 0 | 0 | 0 | 17 |
| **Total** | 138 | 5 | 6 | 739 |

## CPU and OS exclusions

- The alignment suite's `realigned_test` invokes the object rewriter in
  `alignment/realign/src/main.rt`. That helper explicitly targets
  `x86_64-linux`. The declaration generating its alignment matrix is skipped.
- `deep:steps_test` runs the `:deep` generator. Its
  `deep/src/main.rt` also explicitly targets `x86_64-linux`.
- Four `programs/assembly` tests explicitly request
  `x86-64-v4+vbmi2+vnni+vpopcntdq`. These are `avx512`, `avx512_copies`,
  `avx512_instructions` and `floats`. Apple Silicon cannot execute those
  instructions natively.
- The `generate` and `random` helper binaries each specify
  `x86_64-linux` in `src/main.rt`. Neither helper is itself a counted
  test. The random sample has separate sources and a separate verdict.
  No other declaration was skipped for Linux or CPU requirements.

## Original programs/linux group

All seven were executed. `exists`, `signals`, `sockets` and `unclaimed`
matched. Three failed against the original expected output or exit code.

- `options` reported a default keepalive probe count of 8 instead of 9,
  unicast hops of 65535 instead of 64 and minimum socket buffers of 0/0
  instead of 4608/2304.
- `others` exited 1 instead of 42. A repeat with `RATTLE_SHIM_LOG=2`
  showed `tee` returning -38 (ENOSYS) at the first pipe operation.
- `tcp` returned -92 (ENOPROTOOPT) for TCP settings and TCP_INFO.
  The upstream oracle also expected a different output queue result.

## Test environment

`files/plain` initially failed because BSD paste requires a file operand.
The upstream script passed with GNU paste on PATH. The source and expected
output are unchanged. The first `buffer_lists/offsets` attempt used pipes
for standard I/O. Upstream redirects files, so the corrected harness
provides seekable files for positional reads and writes.

## Other observations

- `arrays/large` linked but dyld could not map the shared cache. The
  program aborted before main. Its image includes a 0xe2010000-byte
  __DATA segment. This remains a failure on the original link path.
- `library/collections:refused` initially exceeded 30 seconds in its
  420,000-step B-tree allocation test. The extended test deadline is
  five minutes.
