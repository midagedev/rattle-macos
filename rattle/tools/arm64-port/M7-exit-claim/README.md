# From a successful run to the entry contract

Run `ANTT=/path/to/antt python3 -B check.py` with the repository's AnTT
checker. The test checks [the proof](src/Lib.antt) in an empty cache and
then expects [five type errors](Reject.antt) in a disposable copy.

* `schedule` converts a [finite thread path](../M7-unique-return/) into
  real steps of Rattle's abstract machine. It schedules calls, frame
  reservations, returns and a final halt. It chooses the branch where
  each reservation succeeds. `possible` starts that run from any
  successful placement of the program's static data.
* `initialized` derives such a placement from
  [`IsCorrect`](../../../logic/guarantees/src/Guarantee.antt).
  An impossible initialization cannot start. An undefined one starts in
  a fault and the zero-step run would contradict `ends_well`.
* `ensures` applies `ends_well` to the silent run and transports the
  claim's status along equality of the returned `u8` values.
  [`IsVerified`](../../../logic/guarantees/src/Verified.antt) supplies
  the correctness premise for each admitted input in `verified-exit`.

The conclusion is `∥ (claim i).ensures n [] ∥₁`. It preserves the upstream
propositional truncation. It gives no algorithm for extracting a witness.
Uniqueness alone would be insufficient because every run could abort.
This implication requires a verification proof for the same program,
entry, loader and claim. It does not import a particular `Program.oantt`
as a kernel premise or identify the Linux loader with Darwin.
