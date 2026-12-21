# M7.4 · From Quick instructions to memory events

Run `ANTT=/path/to/antt python3 -B check.py` for the model and eleven
negative checks. Append an unstripped arm64 `quick.o` from the
[M5 atomic fixture](../M5-quick/atomic.rt) for the object check and six
more negative checks. Object mode requires macOS `nm` and `otool`.

## What is checked

* The harness reads the little-endian words of six slices from Mach-O
  text. It selects duplicate symbols by call destination, checks symbol
  bounds, and rejects overlapping text relocations. AnTT checks three BL
  destinations using the measured instruction addresses. It equates
  the publisher and poller including their entries, two helpers, and RMW
  prefixes with the model. Layout changes require review.
* The writer loads 42 at offset 24 of the publishing closure. The
  reader enters the loop at offset 120 of `std::thread::join_task`.
  `producer` tracks the MOVZ and MOV operands through both stores.
  `frame_fields` checks the slot offsets and the successful start branch.
  `ready` and `frame` project the register and slot updates, allowing
  arbitrary volatile register values after the call to `try_start`.
* The projected graph uses the encoded base registers, memory opcodes,
  and MOVZ literals. Given arbitrary same-location reads-from choices
  and a nonzero final flag read, `positive_poll` identifies the publishing
  write. Using [external visibility](../M7-arm-ob/), `delivery` then
  excludes the initial payload write and proves the exact result 42.
  Neither read's source index is supplied as an equality premise.
* `retained` proves by induction that X20 survives any finite number of
  zero samples. `loop` checks the next address, saved return link and
  branch outcome on a miss and the payload reload on a hit. In `history`
  the extra reads have IDs 6 and above, ordered before reads 4 and 5.
  `earlier` checks each extra read of the initial flag. `completed`
  uses external visibility on that entire graph to prove that the
  exiting iteration loads the payload through X8 and ends with X20 = 42.
* Separate local fragments classify LDADDAL and successful CASALB as
  acquire/release pairs. Failed CASALB has an acquire read and no active
  write. These fragments use dummy source and version fields. They do
  not constitute complete executions.

## Remaining assumptions

The graph projects two threads through a terminating iteration with two
distinct aligned 64-bit locations in normal coherent memory. Both start
at zero and each has one subsequent write. The closure receives the
payload pointer in X0 and flag in X1, matching X3 and X2 respectively
on entry to the poller. The calling convention and transfer of these
captures are assumptions. The stack checks and thread start succeed.
`try_start` preserves X20, SP and the caller's private slot at [SP].
The projection omits unrelated register and frame operations. The
untaken overflow and out-of-memory targets remain unconstrained.

For the RMW prefixes X0 is the target pointer
and CAS takes the expected value in X1. The projection assumes standard
register, branch, call, read-value and atomic instruction semantics,
including the meaning of the low-byte comparison. It assumes the listed
control flow and intact private stack. It does not prove whole-program
reachability, progress, correctness of the loader or linker, or the full
Arm memory model. Object extraction and AnTT's native natural-number
extension remain trusted.
