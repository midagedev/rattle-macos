# M7.5 — Incremental ARM64 branch layout

Run `ANTT=/absolute/path/to/antt python3 -B check.py`. The driver checks
the general AnTT proofs and concrete examples, then requires a named
rejection for each altered result. Both passes run without the cache.

The model uses fixed site identities and measures lengths in instruction
words. A width can be zero for a label. The PC of site i is the sum of
widths strictly before i. A width edit at i thus corresponds to an edit at
boundary i + 1 in the [Rust layout oracle](../M6-layout/relax.rs).

* `signed-batch` proves the signed displacement in either direction after
  arbitrary simultaneous growth and shrinkage. The hypothesis balances old
  and new widths at each site. The proof establishes the balance of the
  span before subtracting, so negative edits cannot silently saturate.
* `outside` proves that edits outside the half-open span between endpoints
  leave both signed offsets unchanged, even when both PCs move.
* `monotone` keeps a promoted branch at two words. `stays-wide` proves that
  a failed compact reach test stays false in later growth-only rounds.
  This latter property does not cover rounds that also shrink code.
* The compact proofs check both signs against upstream `branch_field 19`.
  `wide` and `needs-veneer` use A64Branches to certify or reject the
  two-word sequence for invertible conditions. Its unconditional branch
  starts one word after the conditional.
* `fresh-proposal` and `existing-proposal` establish the jump displacement
  computed as `d - 1 + int(fresh && d > 0)`. Widening a one-word source
  moves its later target by one. A simultaneous promotion elsewhere can
  still change this distance, requiring reevaluation in the next round.

This proves arithmetic over unbounded indices and nonnegative widths.
The Rust worklist, integer overflow checks, scheduling, complete fixed-point
iteration, label validity and generation of veneers remain separate.

## Minimality and progress

`mandatory-span` covers both directions. It permits arbitrary changes
outside the span, including shrinking, and requires only that widths
inside do not decrease. An out-of-range short edge remains out of range.

A `Round` can promote any subset of the failing short sites in one
snapshot. Every change must carry a witness for an actual edge and a
failed reach test. Non-branches keep their widths. `Feasible` checks each
conditional site's width and the corresponding imm19 or imm26 reach.
It assumes fixed targets and invertible conditions for wide branches.

`forced` shows that every mandatory promotion also occurs in any feasible
plan at least as wide as this snapshot. Induction over rounds in `below`
extends that property to *all* feasible supersets of the starting plan.
If the final snapshot is feasible, `minimal` proves pointwise least widths
and minimum word count for every finite prefix. Starting with one word per
branch gives the shortest plan in this model. Already-wide branches in
the initial snapshot remain constraints. The comparison excludes edits
that change the edge set, move sites or shrink initial lengths.

`round-bound` proves that a prefix of N sites admits at most N consecutive
rounds that each promote a site in that prefix. This excludes any final
no-change validation pass. Verifying that an implementation schedules
all necessary checks and returns a feasible plan remains separate.
The cascade fixture proves that two promotions are unavoidable even
though the first site starts exactly at the positive compact limit.
