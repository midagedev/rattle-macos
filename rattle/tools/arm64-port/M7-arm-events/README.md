# M7.4 · From Quick instructions to memory events

Run `ANTT=/path/to/antt python3 -B check.py` for the model and six
negative checks. Append an unstripped arm64 `quick.o` from the
[M5 atomic fixture](../M5-quick/atomic.rt) for the object check and four
more negative checks. Object mode requires macOS `nm` and `otool`.

## What is checked

* The harness reads the little-endian words of six slices from Mach-O
  text. It selects duplicate symbols by call destination, checks symbol
  bounds, and rejects overlapping text relocations. AnTT checks both BL
  destinations using the measured instruction addresses. It equates
  the publisher and poller slices, their two helpers, and both RMW
  prefixes with the model. Layout changes require review.
* The writer slice starts 24 bytes into the publishing closure. The
  reader slice starts 120 bytes into the matching `std::thread::join_task`.
  The check includes moves, the stack load, the test and both branches.
  The nonzero branch reaches the payload reload and the zero path loops.
* The projected graph uses the encoded base registers, memory opcodes,
  and MOVZ literals. Given arbitrary same-location reads-from choices
  and a nonzero final flag read, `positive_poll` identifies the publishing
  write. Using [external visibility](../M7-arm-ob/), `delivery` then
  excludes the initial payload write and proves the exact result 42.
  Neither read's source index is supplied as an equality premise.
* Separate local fragments classify LDADDAL and successful CASALB as
  acquire/release pairs. Failed CASALB has an acquire read and no active
  write. These fragments use dummy source and version fields. They do
  not constitute complete executions.

## Remaining assumptions

The graph projects a terminating iteration with two threads and two
distinct aligned 64-bit locations in normal coherent memory. Both start
at zero and each has one subsequent write. The closure starts the slice
with payload in X0 and flag in X1. The poller has flag in X20 and the
payload pointer at [SP]. For the RMW prefixes X0 is the target pointer
and CAS takes the expected value in X1. The projection assumes standard
register, branch, call, read-value and atomic instruction semantics,
including the meaning of the low-byte comparison. It assumes the listed
control flow and intact private stack. It does not prove whole-program
reachability, progress, correctness of the loader or linker, or the full
Arm memory model. Object extraction and AnTT's native natural-number
extension remain trusted.
