# From LC_MAIN to the returned byte

Run `ANTT=/path/to/antt python3 -B check.py /path/to/entry --mutations`
with a retained proof-driver build at `entry.build/prove`. The checker
verifies the signature, requires the executable to equal the proof driver's
copy and stages the same complete image used by [M7-validate](../M7-validate).
The AnTT module is also available as `render(binary, top, symbols)`.
The seven negative tests change only temporary image pages.

[Startup.antt](Startup.antt) locates the unique LC_MAIN in the load
command chain, checks its size and stack size, and translates its offset
in file-backed text. The entry must be the unique defined `_main`.
The proof checks all 60 words of the signed runtime wrapper, their RX
fetches and branch destinations under a common page slide. It specializes
the interpreter to the exact accepted template. Its partial opcode tests
are used only under this template.

* The first 21 instructions save the twelve C registers X19–X30 in a
  96-byte area and issue BL to `_rattle_darwin_start`. The proof checks
  argc, argv, envp, the addresses of the bounds and settings, the requested
  8 MiB stack and 100 KiB reserve, and the link address.
* A null top branches to the checked BRK at `_overflow`. Otherwise the
  wrapper sets the table address and size, switches stacks, installs
  the limit in X27, clears X28 and X29 and retains the C frame base in
  X22. Both pointer-table addresses must agree, so B.EQ skips the loop.
  The final BL must reach the entry thunk and set LR to the AND instruction.
* On normal return the AND writes X6 modulo 256 to W0. For a u8 this is
  the original result. The wrapper switches back to the C stack, restores
  all twelve saved registers and SP, and returns to C's original LR.
  The three retained test executables return 42, 167 and 37 respectively
  for strict subtraction by an immediate, subtraction of two arguments
  and minimum of two arguments.

## Boundaries

The model uses natural-number registers with 31 denoting SP. It assumes
valid aligned machine inputs, a writable C frame above its stack limit,
and a loaded image that matches the verified file at the checked sites.
`Fits` excludes address wrap and requires a 4096-byte-aligned slide. The
helper data labels are checked by row, spelling, section and value.
They still require the actual mapped storage, write permission and
non-aliasing. The C save area and two settings writes use separate slot
banks. Only the executed path through the empty pointer table is modeled.

The C helper's contract supplies a stack top and limit or a null top,
return to the saved link, preservation of SP, X23 and saved slots, and
the ordinary platform ABI. Its allocator, signal and input processing
remain trusted. The thunk's input and output handoff is explicit in
`delivered` and `returned`. It assumes the call returns to LR with X6,
X22 and the saved slots available. The validator connects the thunk's
actual control flow and X6 to that handoff. Darwin and libSystem are
responsible for entering at LC_MAIN and converting main's W0 to the
process exit status. AnTT checks the return to C.
