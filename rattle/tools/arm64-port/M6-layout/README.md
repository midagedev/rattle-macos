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
