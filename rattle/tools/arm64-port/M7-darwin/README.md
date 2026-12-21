# Darwin call encoding

Run ./check.sh on Apple Silicon with the mounts described in M7-branches,
Python 3.10+, Apple command line tools and the adjacent M7-writes directory.

AnTT checks RattleMiniA64.Runtime.assembled on calls_linux followed immediately
by settings_literal. For any 16-bit number, the result is seven exact words
and one zero placeholder with a WordLow relocation to Settings at byte 28.
The first word loads x6. The remaining words locate Settings, load the table
at offset 64 and call entry zero through x16. Missing the literal or exceeding
the immediate field fails assembly in this layout.

compare.py assembles the same sequence with clang for every call number in
shim.h and both immediate endpoints. It checks the instruction bytes and the
placeholder. The relocation is checked in AnTT. A real routine places more
instructions between BLR and its literal. This test layout is for encoding
only and must never be executed. Register preservation, the linker and the
behavior of the C shim require separate checks.

The full system_call routine is checked separately for every mask from 0 to
63 and every 16-bit call number. Lib.antt includes three representative masks.
masks.py generates the remaining 61 proof obligations in a temporary project.
The model expects one MOV Wn,Wn per selected argument, in increasing order,
followed by the frame save, call, result move to x6, frame restore and RET.
The relocation moves by four bytes per selected argument. The full proof run
checks 69 declarations including definitions. The Apple assembler comparison
above covers the shorter layout only.

## Native Mach-O and Darwin behavior

From the inner `rattle/` directory, set `ANTT` and `RATTLE_BIN` to absolute paths
and run `/opt/homebrew/bin/bash tests/rattle-mac/darwin/check.sh`. This needs
the mounts above and a generated `build/call-table`. The first proved build
may spend several minutes checking core and std.

The same program runs in a separate empty directory for each build. It checks
file contents and missing-file errors, a process ID and EOF on a closed pipe,
a worker result and a rejected oversized stack, and loopback TCP bind and
nonblocking accept. The driver checks both transcripts against expected output
and uses the shim log to distinguish their stdout paths. It does not cover
launching a child process or exchanging data over a network.

For an existing unstripped object from that direct build, run
`python3 -B tools/arm64-port/M7-darwin/native.py PATH/parity.linked.o --prove`.
The native emitter in `runtime/src/macos_arm64/routines.rt` uses a 192-byte
frame and a direct BL with a BR26 relocation. The bootstrap proof above uses
a 16-byte frame and a Settings lookup. The two layouts have different bytes.

For each returning system call in `calls.rt`, the checker extracts instructions
at its symbol. AnTT checks the argument narrowing, frame entry, call number,
result move and frame exit against the bootstrap instruction definitions.
The theorem for each concrete fragment assumes the extraction and call table
are correct. The terminating branch for `exit_group` is outside this test.

The test separately compares the full wrappers with clang, checks each branch
relocation to `_rattle_linux_call` and executes the extracted instructions with
the BL redirected to a test function. That function checks SP alignment and
overwrites the caller-saved registers that the wrapper promises to restore.
The harness checks x0–x2, x4–x5, all bits of q0–q7, x6, FP and SP.
The extra saves, branch relocation, loader and external behavior are tested
or trusted, outside the fragment proofs.

## Native CI

The [Darwin workflow](../../../../.github/workflows/arm64-darwin.yml)
builds a baseline compiler on macOS 15 and 26 from a checksum-pinned
bootstrap. It starts with an empty proof cache on each runner. The
[parity test](../../../tests/rattle-mac/darwin/check.sh) compares direct
and proved executions, checks the exit code and the expected syscall log,
and exercises EOF after thread cleanup and TCP data transfer.
The [linked execution test](../M7-path/) then uses the same compiler and
proof cache. A successful run covers those programs on the runner.
The external effects and the OS remain trusted.
