# Two dependent calls in a baseline entry

The [entry](entry/src/main.rt) passes 40 to [next](mylib/src/lib.rt)
and then passes its return value to the same function. Build the small
fixture with a native ARM64 compiler and the normal proof cache.

```sh
cd rattle/tools/arm64-port/M7-two-calls
work=$(mktemp -d)
RATTLE_PROVE_ARGS="--threads 2" /opt/homebrew/bin/bash ../../rattle-mac/build.sh \
  entry.crates --prove -o "$work/entry"
python3 -B check.py "$work/entry" --mutations
```

Set `RATTLE_BIN` and `ANTT` to the corresponding tools. Running
`python3 -B check.py` alone checks the program semantics without an
executable. With the fixture it also verifies the signature, runs the
program, reads the verdict and checks the extracted caller and leaf
bytes in AnTT. Only use a locally trusted executable.

## The return that triggers the second call

[Lib.antt](src/Lib.antt) uses the upstream denotation, thread and machine
relations with [M7-denotation](../M7-denotation/) and
[M7-resolve](../M7-resolve/). The first continuation writes local 1.
It reads that local to request the next invocation. The second continuation
writes local 0 and returns it. `resume-step` pops the first continuation
and exposes the second call. The two leaf frames never have to coexist.

`success` takes a program, successful memory initialization, entry and
leaf lookups, three byte bounds and two successful strict operations.
The intermediate result in the first equation is the input of the second.
The leaf may add or subtract the same constant both times. The witness
gives ten machine steps to a returned value and a separate path to stack
exhaustion when reserving the second leaf frame. Both have empty event
traces. These are possible outcomes (`MayEnd`). No claim is made that
all executions terminate, that the stack will be exhausted or that the
abstract stack policy models a particular real stack limit.

The fixture's 79-byte caller has a literal at byte 49 and two copies of
the same 64-bit item ID at bytes 32 and 60. On the measured signed build,
the two BL instructions at offsets 32 and 48 from `driver::main.thunk`
both reach `mylib::next.thunk`. Between them the code takes the low byte
of X6, stores it at FP−32 and loads it into X0. The process returned 42.
These machine observations require separate instruction proofs to connect
the running executable to the program theorem.

## Native grammar integration

Stage `src/Lib.antt` as `VTwoCalls` with the native validator's import
rewriter and its existing `VResolve`, `Call`, `Dispatch` and `Leaves`
dependencies. Apply [extend_probe](two_calls.py) to its denotation probe.
[parse-main-twice](Decoded.antt) checks the length, empty remainder and
exact semantic function of `twice-packed id x` for every 64-bit ID and
byte argument. Use the resulting function equality with an independent
proof of the caller's location and bytes.

After successful contracts checking, `reject_changes(work, command)`
runs a separate native check with four deliberately false equations.
It changes the first destination, second target, copied local and
returned local independently while preserving the record length.
