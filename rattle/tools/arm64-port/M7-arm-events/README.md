# M7.4 · From Quick instructions to memory events

Run `ANTT=/path/to/antt python3 -B check.py` for the model and sixteen
negative checks. Append an unstripped arm64 `quick.o` from the
[M5 atomic fixture](../M5-quick/atomic.rt) for the object check and twelve
more negative checks. Object mode also runs a native pthread check.
It requires Apple Silicon, `nm`, `otool` and `clang`.

## What is checked

* The harness reads the little-endian words of instruction slices from Mach-O
  text. It selects duplicate symbols by call destination, checks symbol
  bounds, and rejects overlapping text relocations in fixed slices.
  The external call is checked separately. AnTT checks six direct BL
  destinations using the measured instruction addresses. It equates
  the publisher and poller including their entries, two helpers, and RMW
  prefixes with the model. Layout changes require review.
* `handoff` tracks the two zeroed words at main's SP+16 and SP+24.
  It follows their pointers through the four-word capture at SP+32,
  the copy in `join_task`, the `try_start` frame, the allocated job
  and the two closure thunk loads. The pointer order matches X3 and
  X2 at poller entry. The two 8-byte locations are adjacent. `spawned`
  uses this equality to connect the publisher and the polling proof.
* `preserved` checks the projected save and restore of X19 and X20,
  local writes below the caller's private slot and the stack adjustment
  of 64 plus 16 bytes. Both successful returns from `try_start` have the
  same epilogue. The object checks include both calls to `_spawn`, the
  first attempt and the retry after releasing retained memory.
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

## Darwin thread boundary

* The harness checks a unique external PC-relative BR26 relocation to
  `_pthread_create` on a zero-displacement BL. The object supplies the
  instruction words including the ADR that points 144 bytes ahead to the
  callback. The words are checked before the harness executes them.
* `request` models X0 pointing to writable pthread storage at SP, X1 as
  null attributes, X2 as the start address and X3 as the header pointer.
  Based on the Darwin `pthread_create(3)` manual, `Created` assumes success
  (status zero), execution at X2 and the fourth argument in callback X0.
  It imposes no order between parent return and child entry.
* `Published` requires the initialized header and job words to be visible
  and unchanged until consumed. `callback_args` derives the descriptor in
  X7 and the job pointer in X0 at worker entry. `callback_job` proves
  all six job words match the packed structure, including the ordered
  payload and flag pointers. `bootstrap_fields` checks the descriptor
  load at X7 minus eight and the BLR register.
* The probe uses the selected instructions with a real pthread, then
  joins it and checks the returned pointer. It substitutes its own
  descriptor, worker, stack storage and epilogues. It omits VM setup,
  detach, TLS initialization and the switch to a Rattle stack.

## Remaining assumptions

The graph projects two threads through a terminating iteration with two
distinct aligned 64-bit locations in normal coherent memory. Both start
at zero and each has one subsequent write. The stack checks and
thread start succeed. Stack and heap regions are disjoint, aligned
and large enough for the accesses, without address wraparound. Stack
saves and transfers model entire 64-bit slots by their byte offsets.
The allocator supplies a fresh 48-byte job in X19. The runtime sets up
a separate header region and preserves X20 and X28 until the header
stores. Callback initialization preserves X19. The dynamic descriptor
must select the intended worker. The generic worker has to deliver the
first two job words to the closure thunk before their storage is reused.
The proof does not interpret that worker or the Darwin scheduler.

The projected paths omit allocator calls, shortcut initialization,
failure cleanup and unrelated registers. These omitted operations and
nested calls must preserve the live private slots and return SP unchanged.
The untaken overflow and out-of-memory targets remain unconstrained.

For the RMW prefixes X0 is the target pointer
and CAS takes the expected value in X1. The projection assumes standard
register, branch, call, read-value and atomic instruction semantics,
including the meaning of the low-byte comparison. It assumes the listed
control flow and intact private stack. It does not prove whole-program
reachability, progress, correctness of the loader or linker, or the full
Arm memory model. Object extraction and AnTT's native natural-number
extension remain trusted.
