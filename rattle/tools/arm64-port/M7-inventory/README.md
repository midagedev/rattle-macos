# M7.1 · Native encoder review

[Browse the inventory](INVENTORY.md) for every function in
[arm64/encode/src](../../../compiler/backend/arm64/encode/src).
Run `python3 -B check.py` here. Python 3.10+ suffices on macOS or Linux.

The checker scans all six Rattle modules, including private declarations.
Each qualified function must occur exactly once in [families.txt](families.txt).
A public `word` entry constructs an instruction, including aliases and
selectors that can return an optional word. Helpers include immediate and
field encoders and private functions shared by several public encoders.
The review groups are editorial. One function can select multiple opcodes,
widths or operand forms, and several functions can encode the same operation.

**No row certifies complete verification.** Evidence links point to related
models, tests or individual cases. Some models use the bootstrap encoder
or Apple assembly fixtures. They do not by themselves establish equivalence
with the native function. A dash means no evidence link was assigned.
There is no instruction coverage percentage. The inventory excludes code
outside this crate, including words emitted directly elsewhere.

## Maintenance

The scanner expects the crate's current top-level function syntax. It
rejects unfamiliar `fn` lines. It is a review gate, not a Rattle parser.
The checked-in report pins normalized source text by SHA-256 so a changed
opcode, new enum variant or comment also requires review. Five in-memory
mutations exercise missing entries, unsupported syntax, duplicates, broken
evidence links and a changed branch opcode.

After reviewing the source diff and updating classifications or links, run
`python3 -B check.py --refresh`, inspect the generated report diff and rerun
without the flag. CI should never refresh the report.
