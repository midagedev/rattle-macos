# Upstream tests on Apple Silicon

[Recorded results by suite](RESULTS.md) · [Individual verdicts](results.tsv)

Use a native arm64 Mac with Python 3.9+, Xcode Command Line Tools and
Homebrew Bash. The original `files/plain` script also needs GNU `paste`
from Homebrew `coreutils`. Run from the inner `rattle/` directory with
a matching compiler and optionally its bundle in `RATTLE_LIB`.
The runner builds and executes trusted upstream code. Some programs
exercise loopback sockets. Avoid concurrent runs of the same test, since
`buffer_lists/messages` binds a fixed port. Each process uses one
low-priority build worker. Use fresh paths without commas or spaces.

```sh
export RATTLE_BIN=/absolute/path/to/rattle
tools=tools/arm64-port/upstream-tests
out=$(mktemp -d)
python3 -B "$tools/check.py" --inventory "$out/inventory"
python3 -B "$tools/check.py" "$out/smoke"
```

The default ten-program smoke test is a subset of the larger sample group.
To run the broader suite, collect failures without stopping the next group.

```sh
status=0
for g in sample examples core linux dialect language library misc lists; do
  python3 -B "$tools/check.py" --group "$g" "$out/$g" || status=1
done
python3 -B "$tools/report.py" "$out/inventory" "$out"/sample "$out"/examples \
  "$out"/core "$out"/linux "$out"/dialect "$out"/language "$out"/library \
  "$out"/misc "$out"/lists --write "$out/results.tsv"
test "$status" = 0
```

Use `--shards 2 --shard 0` and `--shards 2 --shard 1` in separate output
directories to split a group by the index in the sorted inventory.
Use `--group linux --only programs/linux/exists:exists` to isolate that case.
The report accepts partial runs and counts each declaration once. Pass older results first. Each later executed verdict
replaces its earlier result with a warning. An unrun row never replaces a
verdict. The report prints counts even on failing runs. The test runner
returns a nonzero status on failure.

## Inputs and scope

The [original upstream commit](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/tests)
must be in local git history. The runner extracts its tests and linked
third-party test sources into the output folder. Expected results, programs
and BUILD files come from that commit. The compiler, standard library,
runtime and build tools come from the port.

`cases.tsv` counts calls ending in `_test` in the syntax trees of
`tests/**/BUILD.bazel`, without evaluating Starlark. The 888 sites include
794 program, 33 logic, 32 errors, 9 rattle, 8 sh, 5 joined, 3 theorem,
2 proves, 1 realigned and 1 imports declaration. One comprehension is
one site, even if it generates several targets. Tests generated inside
macros and tests outside this tree are outside the inventory.

- **sample** covers arrays, buffer lists and the original smoke selection.
- **examples** completes first programs and files, including two original
  shell scripts. It also builds the random sample with its local library.
- **core** covers programs using the implicit core dependency only.
- **linux** executes all seven original `programs/linux` tests on Darwin,
  including the TERM handshake after the child's first output.
- **dialect**, **language**, **library** and **misc** cover other literal
  standard library cases and reference paths for assembly tests without a
  processor requirement. A pass here says nothing about x86 instructions.
- **lists** covers 116 programs from 17 reviewed comprehensions and the standalone panic test.
  A site passes only if every expanded member passes. See `members.tsv`
  in its case directory for individual results.

## Interpreting verdicts

A program passes after an unproved baseline build, an arm64 architecture
check, the expected shell exit status and byte-identical stdout. A negative
exit in the detail column denotes a signal. For example, `-4` corresponds
to the upstream shell status 132. The harness supplies declared input or EOF
and the declared arguments or a scratch directory. It preserves program
logs, expected bytes, both output streams and executables. A shell test
must build all its programs and pass its original script. Regular programs have a five-minute deadline. The TERM handshake and shell
tests have 30-second deadlines.

Failures include build errors, timeouts and oracle mismatches. Skips
require an explicit unsupported target or processor. Unrun includes
unselected cases, unsupported BUILD expressions, FFI dependencies, special
build flags and resource limits, and Bazel-specific harnesses. These
counts cover baseline behavior only. They do not certify the interpreter,
proof variants, constant evaluation settings, O3 or upstream's Bazel runner.
