# Logical immediates in ARM64 O3

Run `ANTT=/path/to/antt python3 -B check.py --object /path/to/leaves.o`
with the object retained by [M6-o3](../M6-o3/). The driver also accepts
`M6_O3_OBJECT`. Without an object it runs the general proof and four
small fixtures only. It rechecks the imported modules in both passes.

The fixture uses leaves 176 through 271. They cover AND, ORR and EOR,
W and X, a literal on either side, and eight literal values. The driver
reads each symbol and the exact instruction sequence including RET. It
requires 48 immediate and 48 register cases.

* `legal` rejects invalid element sizes, all-ones elements and the N bit in
  W form. The decoder reuses [A64Refinement](../M7-refinement/)'s
  rotated, repeated 64-bit mask and takes its low 32 bits for W.
* `direct` proves the resulting register map for every incoming register
  map. The witness checks the opcode, width, source, destination, mask
  legality and decoded magnitude. `side` proves both orders using native
  bitwise commutativity.
* `fallback` models the fixture's MOVZ X16 or ORR X16 from XZR, optional MOVK halfword
  replacements and register logical instruction in the selected order.
  It proves the returned integer for every initial X0. X16 is scratch.
  A W input and literal are both truncated, including when the literal
  has nonzero bits above bit 31.

Negative tests change one instruction per witness and reject three
reserved field forms. The driver assumes fixture naming, source ordering,
Mach-O extraction and the local target semantics. It checks actual
returned words against a model of Mid's bitwise operations. It does not
prove general encoder completeness, function control flow or equivalence
of arbitrary compiler source to its generated code.
