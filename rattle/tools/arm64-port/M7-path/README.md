# M7 · One baseline call from source to execution

Run `python3 -B tools/arm64-port/M7-path/check.py` from the inner `rattle/` directory
on Apple Silicon. Set `RATTLE_BIN` and `ANTT` to absolute paths to the native compiler
and checker. Use the [bootstrap mounts](../M7-branches/README.md), generated
`build/call-table`, Homebrew Bash, Python 3.10+ and Xcode Command Line Tools.
The first run can take several minutes to prove the standard library.
Run on an unchanged checkout with a trusted compiler and proof cache.

Pass `--typed` to run the same test as the Darwin CI workflow on macOS
15 and 26. This combines `--validate-entry` and `--validate-crate mylib`
in one build, verifies the [validation report](../M7-validate/) against the
published file and verdict, then repeats the link with freshly compiled
Darwin objects. Typed validation also [reruns the verdict](../M7-verdict-replay/)
in an empty output cache and checks the [selected function bindings](../M7-verdict-link/).
The report check requires the two IDs, the claimed byte, the fresh verdict
and the compiled proof modules for this profile. Negative controls include a modified runtime instruction
with a new ad hoc signature. The modified file is never executed.

The [fixture](../M4.3/crates/) calls `mylib::next(41)` from `app::main`.
The precondition requires an input below 42 and the contract bounds the
result by 42. The expected exact result comes from the implementation.

The check matches the app::main and mylib::next records in the replay
and verdict MIR, including both symbol IDs. It checks the call target,
the argument 41 and the rest of the caller record against a pinned layout.
The structural check matches every verdict item against regenerated MIR
by ID, kind, name and payload. For app and mylib it also checks the reverse
direction. The parser is trusted. Replay does not establish which MIR the
native code generator consumed.
[M7.2](../M7-mir-step/) requires a single matching
71-byte MIR fragment in the verdict plus seven instruction words in both
the object and executable. AnTT decodes the argument 41 and increment 1
from the two packed function bodies and checks the byte addition. The
decoder accepts only the two layouts used here. [M7.8](../M7-compose/) checks the successful
call path in that executable and models both stack frames and returns.
The [bounded execution check](../M7-execution/) fetches bytes through
the Mach-O segment mapping by physical PC and executes the modeled instructions for variable initial registers, stack limits and memory.
It compares the final X6 with the evaluated MIR and checks both short-stack traps.
The object and executable must agree on all 33 resolved words in the two
functions and the breakpoint. External calls have separate relocation checks.
[Section mapping](../M7-layout/) checks that file offsets and virtual
addresses agree in this same signed executable under a common slide.
The fetch proof connects 132 extracted bytes to 33 instruction words
at their slid addresses, assuming the loader preserves those bytes.
Executing the fetched BL in the model reaches `mylib::next.thunk` and
sets X30 to the address immediately after the call.
[Register liveness](../M7-allocation/) tracks the value from X0 to X6
through ten operations on the successful path. The slot separation proof
uses the 96-byte caller frame and 112-byte callee frame. These checks leave the
general lowering and Darwin exception delivery open. The checker verifies the branch
and breakpoint encoding, then tests both stack limits in a separate probe.
The signed program must return 42 with a 256 KiB stack and report an invalid
`RATTLE_STACK_BYTES` setting before SIGTRAP in a separate startup test.

| Stage | Evidence | What remains open |
| --- | --- | --- |
| Source → MIR | The Mac proof driver checks contracts, typing and the program verdict. The test requires its MIR output and identical driver and wrapper executables. | The verdict covers MIR. The baseline emitter compiles the same sources separately. Establish that its input agrees with that exact verdict MIR. |
| MIR → execution | The interpreter runs per-crate MIR regenerated from the recorded object arguments, including library features. Both interpreter and executable must return 42. | The interpreter expects a different serialization from verdict MIR. Equal exit status tests one observation. Prove simulation of the reachable instructions, memory and calls. |
| Native baseline → object | The driver records the baseline object list. A second link of these objects produces a relocatable Mach-O. At the fixture's entry we expect the literal 41 followed by a direct BL. | Relate native instruction selection and register allocation to MIR. [Write proofs](../M7-writes/) cover individual operations. |
| Object → signed executable | AnTT checks the extracted internal BL at both addresses against [call_at and Reaches](../M7-branches/). It checks a third BL at the first observed external BR26 site after resolution to the Darwin shim. | The [relocation append proof](../M7-relocations/) needs an offset bound. Prove it for each caller, plus symbol resolution, section placement, branch ranges and image loading for the whole file. |
| Darwin execution | The test checks the code signature and runs the binary. [Native wrapper tests](../M7-darwin/) separately exercise preservation and alignment. | The external call site is present in the binary. This fixture does not establish that it runs. |

The six generated proofs cover encoding and destination arithmetic for three
concrete 32-bit words. The bridge trusts the test script, the symbol and
relocation reports from `nm` and `otool`, the Mach-O reader and little-endian
extraction. This narrow fixture expects the current thunk labels and call
offset, and a shared text-relative position for the selected shim call.
A layout change requires review. The checker runs with `--no-cache` and
uses AnTT's kernel and native extensions.

Remaining execution assumptions include Apple Silicon instruction semantics,
correct PC and link-register updates, aligned stacks and valid memory, ABI
agreement, enough resources, correct startup and shutdown, and the behavior
of dyld, the Darwin shim, libSystem and the kernel. The scope excludes Quick,
O3, foreign user code, concurrency and a general end-to-end theorem.

## Linked calls under an image slide

The same command also checks the complete set of external BR26 relocations
to `_rattle_linux_call` reported by `otool` for this object. On the baseline
fixture this produced 301 sites and 306 admitted declarations in a second,
uncached AnTT project. The count depends on the runtime version.

For each site, [relocations.py](relocations.py) extracts the unresolved and
linked little-endian words, the linked PC and the shim symbol address.
[slide.antt](slide.antt) checks a zero-addend BL, the signed 28-bit byte
distance bounds, four-byte alignment and equality of the linked word with
the masked BR26 patch. The model adds 2^28 before dividing by four, giving
the same low 26 bits on aligned displacements, including negative ones.

The generated proofs also check the opcode and displacement equation
directly from each linked word, including the internal call. For every
common nonnegative slide that keeps the target in 64 bits and every initial
state at the slid PC, the [projected A64 step](../M7-steps/src/Lib.antt)
sets PC to the slid target, sets X30 to the next instruction modulo 2^64,
and preserves the abstract payload. A separate RET X30 lemma assumes the
callee has restored the saved continuation. No callee execution is assumed
by the BL proof itself.

The executable linker implementation in
[executable.rt](../../../compiler/backend/link/src/macho/executable.rt)
is still trusted. This checks concrete outputs using a mathematical model.
It does not prove the linker, stub selection, nonzero addends, or the
completeness of the tool-reported relocation table. A hardware interpretation
also requires valid aligned code mappings and a loader that preserves these
words and slides both endpoints equally.
