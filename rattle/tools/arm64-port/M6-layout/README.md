# Iterative ARM64 branch layout experiment

Run `python3 -B check.py` with Rust installed. On macOS, append the path
to a zero-based ARM64 Mach-O object containing the old three-word Boolean
sequences to check the effect of replacing them with single instructions.
The object is read only. This experiment is outside the compiler.

Each round scans the direct edges against a sorted prefix sum of size
changes. Up to four workers read the same immutable input and propose
encodings for edges whose displacement changed. The coordinator merges
in input order. Out-of-range B.cond becomes an inverted condition skipping
one B. Each site can grow once, so at most one round per conditional plus
a final check is needed. This assumes fixed initial edits, preserved order
and no dynamic padding. AL/NV widening and jumps needing veneers fail.
See [displacement arithmetic](../M7-relax/README.md) for the modeled subset.

The harness compares with full serial recomputation and decodes final
targets. A synthetic cascade takes three rounds. For 32 six-branch layouts
it also enumerates all 64 width assignments each, checking feasibility and
that every feasible assignment includes every chosen promotion.

On 2026-12-21 a local pre-fold O3 object gave 2,641 candidate folds,
13,247 local B, BL and B.cond edges, 3,859 changed encodings and 9,388
unchanged in one round. A separate dense PC map checked displacements.
The scan still visits every edge. These counts measure neither speedup
nor executable size. Relocated branches are excluded. Producing an image
would also require handling other PC-relative instructions, alignment,
relocations, symbol references and metadata.

## Check two emitted objects

Run `python3 -B pair.py BEFORE/native.o AFTER/native.o --mutations` on
the two [17-crate builds](../M6-bool/). The optional mutations expect
the particular jump to a UDF trap in this fixture. The checker aligns
the actual objects by counting each Boolean sequence once and skipping
untargeted zero words. It retains targeted UDF traps, and compares the
opcode, non-displacement bits and normalized destination of each local
direct branch. It also checks condition codes at corresponding sites.

On December 21 both builds matched at 2,641 conditions and 13,248
edges (including compare/test branches). Changing a trap destination
or condition was rejected. This comparison assumes the same order of
code and embedded data. It does not establish equivalence of other
instructions, relocated calls, fallthrough paths or untargeted zeros.
