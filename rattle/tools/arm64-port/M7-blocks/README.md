# M7.2 and M7.8 · Finite paths of MIR comparisons

Run `ANTT=/absolute/path/to/antt python3 -B check.py` with the
[MIR edge](../M7-mir-edge/) dependencies.

`simulate` proves by list induction that a valid finite sequence of
conditional edges reaches the specified PC while preserving LR and an
arbitrary unchanged state payload. Each edge records its site, operands,
comparison and outcome. `Path` requires the current PC to equal that site,
checks the MIR result using `int_binary`, and requires a matching ARM64
condition and an in-range target. The machine run computes comparison
flags and executes the encoded B.cond word independently of the supplied
outcome. [Wide.transfer](../M7-mir-edge/src/Wide.antt) connects these
steps, and the induction hypothesis runs from the actual successor.

The four-edge witness uses signed less-than and unsigned greater-or-equal.
It visits 256, 288, 256 and 288 before falling through to 292. Five negative
checks reverse displacement, corrupt fallthrough, restart from the previous
state, force a wrong outcome or change the unsigned branch condition.

`fixed` proves the same result for `fetch-run`, which reads branch
words from a single immutable partial map at the current PC. Every visit
requires an `Installed` proof. The concrete program contains 0x5400010B
at 256 and 0x54FFFF02 at 288. The checker rejects fetching at PC+4 and
changing the signed condition. A third mutation changes the destination
on the final untaken edge only. That preserves the MIR path but fails
installation because the branch at 288 would require two different words.

This projects only comparison and branch behavior. It assumes the supplied
operands at each visit, including the changed loop input, and a valid Match
proof for each comparison. It does not establish a mapping from a Mach-O file to this word image, the
instructions between sites, register allocation, arbitrary MIR block bodies
or termination. The witness models a projected trace.
