# Upstream test counts on Apple Silicon

Written by `table.py` from `targets.tsv`. One row is one target in one variant:
`-` is a test without variants, `baseline`, `dev`, `o3` and `o3_crates` are native code generators,
`interpret` runs the MIR, and `darwin` and `darwin-dev` repeat a Linux-only test with macOS's value or C.

`Unrun` rows have no verdict yet. No `o3` row ran, since native -O3 is experimental.

| Suite | Variant | Pass | Fail | Skip | Unrun |
| --- | --- | ---: | ---: | ---: | ---: |
| tests/alignment | - | 0 | 0 | 12 | 0 |
| tests/arrays | baseline | 14 | 1 | 0 | 0 |
| tests/arrays | dev | 14 | 1 | 0 | 0 |
| tests/arrays | interpret | 4 | 0 | 0 | 8 |
| tests/arrays | o3 | 0 | 0 | 0 | 3 |
| tests/arrays | o3_crates | 0 | 0 | 0 | 3 |
| tests/buffer_lists | baseline | 3 | 0 | 0 | 0 |
| tests/buffer_lists | dev | 3 | 0 | 0 | 0 |
| tests/config | - | 2 | 2 | 0 | 4 |
| tests/config | baseline | 30 | 1 | 19 | 3 |
| tests/config | dev | 30 | 0 | 19 | 2 |
| tests/deep | - | 0 | 0 | 1 | 0 |
| tests/dialect | - | 10 | 0 | 0 | 2 |
| tests/dialect | baseline | 161 | 0 | 0 | 0 |
| tests/dialect | dev | 161 | 0 | 0 | 0 |
| tests/dialect | interpret | 0 | 0 | 0 | 159 |
| tests/dialect | o3 | 0 | 0 | 0 | 5 |
| tests/dialect | o3_crates | 0 | 0 | 0 | 5 |
| tests/errors | - | 286 | 0 | 0 | 0 |
| tests/expansion | baseline | 4 | 0 | 0 | 0 |
| tests/expansion | dev | 4 | 0 | 0 | 0 |
| tests/expansion | interpret | 0 | 0 | 0 | 4 |
| tests/ffi | - | 1 | 0 | 7 | 1 |
| tests/ffi | baseline | 17 | 9 | 1 | 0 |
| tests/ffi | darwin | 8 | 0 | 0 | 0 |
| tests/ffi | dev | 17 | 8 | 1 | 1 |
| tests/ffi | o3 | 0 | 0 | 0 | 8 |
| tests/ffi | o3_crates | 0 | 0 | 0 | 8 |
| tests/files | - | 0 | 0 | 0 | 2 |
| tests/files | baseline | 4 | 0 | 0 | 0 |
| tests/files | dev | 4 | 0 | 0 | 0 |
| tests/files | interpret | 0 | 0 | 0 | 1 |
| tests/first_programs | baseline | 26 | 0 | 0 | 0 |
| tests/first_programs | dev | 26 | 0 | 0 | 0 |
| tests/first_programs | interpret | 0 | 0 | 0 | 26 |
| tests/language | - | 57 | 1 | 0 | 0 |
| tests/language | baseline | 157 | 0 | 0 | 0 |
| tests/language | darwin | 1 | 0 | 0 | 0 |
| tests/language | dev | 157 | 0 | 0 | 0 |
| tests/language | interpret | 0 | 0 | 0 | 152 |
| tests/language | o3 | 0 | 0 | 0 | 27 |
| tests/language | o3_crates | 0 | 0 | 0 | 27 |
| tests/library | - | 5 | 0 | 0 | 0 |
| tests/library | baseline | 345 | 4 | 4 | 0 |
| tests/library | darwin | 3 | 0 | 0 | 0 |
| tests/library | dev | 122 | 1 | 1 | 229 |
| tests/library | interpret | 0 | 0 | 0 | 249 |
| tests/library | o3 | 0 | 0 | 0 | 22 |
| tests/library | o3_crates | 0 | 0 | 0 | 22 |
| tests/main | baseline | 5 | 0 | 0 | 0 |
| tests/main | dev | 0 | 0 | 0 | 5 |
| tests/main | interpret | 0 | 0 | 0 | 5 |
| tests/panic | baseline | 1 | 0 | 0 | 0 |
| tests/panic | dev | 0 | 0 | 0 | 1 |
| tests/panic | interpret | 0 | 0 | 0 | 1 |
| tests/programs | - | 18 | 0 | 0 | 3 |
| tests/programs | baseline | 112 | 3 | 4 | 1 |
| tests/programs | dev | 0 | 0 | 4 | 115 |
| tests/programs | interpret | 0 | 0 | 4 | 94 |
| tests/programs | o3 | 0 | 0 | 2 | 12 |
| tests/programs | o3_crates | 0 | 0 | 2 | 12 |
| tests/prover | - | 1 | 0 | 0 | 37 |
| tests/prover | baseline | 21 | 0 | 0 | 0 |
| tests/prover | dev | 0 | 0 | 0 | 21 |
| tests/prover | interpret | 0 | 0 | 0 | 21 |
| tests/prover | o3 | 0 | 0 | 0 | 1 |
| tests/prover | o3_crates | 0 | 0 | 0 | 1 |
| tests/random | baseline | 1 | 0 | 0 | 0 |
| tests/random | dev | 0 | 0 | 0 | 1 |
| tests/random | interpret | 0 | 0 | 0 | 1 |
| tests/rules | - | 2 | 0 | 11 | 1 |
| tests/runner | - | 6 | 0 | 0 | 1 |
| tests/unproved | - | 12 | 4 | 0 | 2 |
| tests/unproved | baseline | 1 | 0 | 0 | 1 |
| tests/unproved | darwin | 3 | 0 | 0 | 0 |
| tests/unproved | dev | 0 | 0 | 0 | 1 |
| tests/unproved | interpret | 0 | 0 | 0 | 1 |
| **All** | - | 400 | 7 | 31 | 53 |
| **All** | baseline | 902 | 18 | 28 | 5 |
| **All** | darwin | 15 | 0 | 0 | 0 |
| **All** | dev | 538 | 10 | 25 | 376 |
| **All** | interpret | 4 | 0 | 4 | 722 |
| **All** | o3 | 0 | 0 | 2 | 78 |
| **All** | o3_crates | 0 | 0 | 2 | 78 |
| **All** | **all** | 1859 | 35 | 92 | 1312 |

## Reasons for each fail and skip

### Real bug: 1 row

- **fail**, TIOCOUTQ fails on every socket, since the shim passes it to macOS, which has SO_NWRITE instead; the test's other differences are TCP_INFO, TCP_QUICKACK, TCP_USER_TIMEOUT and TCP_RTO_*, which are Linux-only: `programs/linux/tcp:tcp` (baseline)

### Linux-only: 112 rows

- **fail**, calls tee and splice, which macOS lacks; its later checks did not run: `programs/linux/others:others` (baseline)
- **fail**, checks the ELF imports step; the darwin row leaves that step out: `unproved:damaged_test`
- **fail**, declares variadic snprintf without its marker, which Apple's ABI needs; the darwin row has it: `ffi/values:values` (baseline), `ffi/values:values` (dev)
- **fail**, expects Linux's default probe count, hop limit and least buffer sizes: `programs/linux/options:options` (baseline)
- **fail**, expects Linux's device number of /dev/null; the darwin row has macOS's: `library/io:extensions` (baseline), `library/io:extensions` (dev)
- **fail**, expects SIGSEGV from a guard page; macOS sends SIGBUS, as the darwin row checks: `ffi/overflow:overflow` (baseline), `ffi/overflow:overflow` (dev)
- **fail**, expects the executable to be patched in place, as ELF is; the darwin row leaves out that line: `unproved:incremental.baseline_test`, `unproved:incremental_test`
- **fail**, expects x86_64 and .so; the darwin row expects aarch64 and .dylib: `library/process:variables` (baseline)
- **fail**, its C helper calls glibc's clearenv; the darwin row replaces the call: `ffi/environment:cleared` (baseline), `ffi/environment:cleared` (dev), `ffi/environment:replaced` (baseline), `ffi/environment:replaced` (dev)
- **fail**, its C helper needs glibc's feature macros; the darwin row runs it with Darwin's: `ffi/callbacks:callbacks` (baseline), `ffi/callbacks:callbacks` (dev), `ffi/late_return:late_return` (baseline), `ffi/late_return:late_return` (dev), `ffi/two_words:two_words` (baseline), `ffi/two_words:two_words` (dev)
- **fail**, makes a file name that is not UTF-8, which APFS refuses; the darwin row uses UTF-8: `library/paths:tree` (baseline)
- **fail**, over 2 GiB of static data; a C program with a 2.2 GB static does not start on macOS either: `arrays/large:large` (baseline), `arrays/large:large` (dev), `config:large_data` (baseline), `ffi/large:large` (baseline)
- **fail**, passes 2.2 GB by value, which this port refuses to compile; over 2 GiB of static data; a C program with a 2.2 GB static does not start on macOS either: `ffi/large_values:large_values` (baseline), `ffi/large_values:large_values` (dev)
- **fail**, sends multicast from a loopback socket, which macOS refuses without IP_MULTICAST_IF: `library/net:options` (baseline)
- **fail**, the expected message names x86_64-linux; the darwin row names this target: `language/errors:target_test`
- **skip**, is x86 assembly and needs AVX-512: `programs/assembly/avx512:avx512` (baseline), `programs/assembly/avx512:avx512` (dev), `programs/assembly/avx512:avx512` (interpret), `programs/assembly/avx512:avx512` (o3), `programs/assembly/avx512:avx512` (o3_crates), `programs/assembly/avx512_copies:avx512_copies` (baseline), `programs/assembly/avx512_copies:avx512_copies` (dev), `programs/assembly/avx512_copies:avx512_copies` (interpret), `programs/assembly/avx512_copies:avx512_copies` (o3), `programs/assembly/avx512_copies:avx512_copies` (o3_crates), `programs/assembly/avx512_instructions:avx512_instructions` (baseline), `programs/assembly/avx512_instructions:avx512_instructions` (dev), `programs/assembly/avx512_instructions:avx512_instructions` (interpret), `programs/assembly/floats:floats` (baseline), `programs/assembly/floats:floats` (dev), `programs/assembly/floats:floats` (interpret)
- **skip**, its tool targets x86_64-linux: `alignment:foreign_16_kib_test`, `alignment:foreign_4_gib_test`, `alignment:foreign_8_mib_test`, `alignment:hosted_16_kib_test`, `alignment:hosted_4_gib_test`, `alignment:hosted_8_mib_test`, `alignment:library_16_kib_test`, `alignment:library_4_gib_test`, `alignment:library_8_mib_test`, `alignment:standalone_16_kib_test`, `alignment:standalone_4_gib_test`, `alignment:standalone_8_mib_test`, `deep:steps_test`
- **skip**, joins an ELF image; tests/rattle-mac/library covers Mach-O libraries: `ffi/images:fixed`, `ffi/images:static`, `ffi/images:static_movable`, `ffi/library:baseline`, `ffi/library:c_main`, `ffi/library:o3`, `ffi/rust/host:host`
- **skip**, sets a stack or address limit that macOS refuses: `config:deeper_finishes` (baseline), `config:deeper_finishes` (dev), `config:deeper_fits_the_default` (baseline), `config:deeper_fits_the_default` (dev), `config:hosted_deeper_finishes` (baseline), `config:hosted_deeper_finishes` (dev), `config:hosted_deeper_fits_the_default` (baseline), `config:hosted_deeper_fits_the_default` (dev), `config:hosted_in_main_has_a_huge_limit` (baseline), `config:hosted_in_main_has_a_huge_limit` (dev), `config:hosted_in_main_has_no_limit` (baseline), `config:hosted_in_main_has_no_limit` (dev), `config:hosted_in_main_overflows_the_default` (baseline), `config:hosted_in_main_overflows_the_default` (dev), `config:hosted_in_main_retries_with_less` (baseline), `config:hosted_in_main_retries_with_less` (dev), `config:hosted_in_main_retries_with_the_default` (baseline), `config:hosted_in_main_retries_with_the_default` (dev), `config:hosted_in_thread_fits_the_default` (baseline), `config:hosted_in_thread_fits_the_default` (dev), `config:hosted_in_thread_overflows_the_default` (baseline), `config:hosted_in_thread_overflows_the_default` (dev), `config:in_main_has_a_huge_limit` (baseline), `config:in_main_has_a_huge_limit` (dev), `config:in_main_has_no_limit` (baseline), `config:in_main_has_no_limit` (dev), `config:in_main_overflows_the_default` (baseline), `config:in_main_overflows_the_default` (dev), `config:in_main_retries_with_less` (baseline), `config:in_main_retries_with_less` (dev), `config:in_main_retries_with_the_default` (baseline), `config:in_main_retries_with_the_default` (dev), `config:in_thread_fits_the_default` (baseline), `config:in_thread_fits_the_default` (dev), `config:in_thread_ignores_a_limit_above_memory` (baseline), `config:in_thread_ignores_a_limit_above_memory` (dev), `config:in_thread_overflows_the_default` (baseline), `config:in_thread_overflows_the_default` (dev), `ffi/threads:threads` (baseline), `ffi/threads:threads` (dev), `library/io:many_readers` (baseline), `library/io:many_readers` (dev), `library/pointers/heap:reclaimed` (baseline), `library/pointers/heap:refused` (baseline), `library/pointers/heap:unclaimed` (baseline)

### Native -O3 missing: 3 rows

- **fail**, stops at an -O3 option; its later checks did not run: `unproved:refusals_test`
- **fail**, stops at its first -O3 build; its later checks did not run: `config:limits_run_test`, `config:limits_test`

### Build infrastructure: 11 rows

- **skip**, reads Bazel's action graph, and the port does not use Bazel: `rules:proved_binary_test`, `rules:proved_foreign_test`, `rules:proved_library_test`, `rules:proved_o3_test`, `rules:proved_tests_test`, `rules:theorem_test`, `rules:unproved_binary_test`, `rules:unproved_foreign_test`, `rules:unproved_library_test`, `rules:unproved_o3_test`, `rules:unproved_tests_test`
