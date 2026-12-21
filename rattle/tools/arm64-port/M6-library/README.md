# Repeated library expressions

Use the [Rattle AST probe](../M6-ast/) and the 17 retained
[MIR files](../M6-reuse/). Run from the port directory with a fresh
index path outside the repository.

```sh
python3 -B M6-library/test.py
python3 -B M6-library/scan.py "$PROBE" "$MIR" "$INDEX"
python3 -B M6-library/replay.py "$INDEX" "$MIR"
```

The parser found 8,641 bodies containing 249,144 nodes other than Absent.
The scan counts an outermost subtree once if a different library has it,
including the first library. This differs from the earlier incremental
measurement. Identifier and number slots preserve repeated spellings.

| Minimum nodes | Exact syntax | Consistent slots |
| --- | ---: | ---: |
| 8 | 2.43% | 24.82% |
| 32 | 0.00% | 0.09% |

The retained workload has MIR for five of the seven libraries with
parsed bodies. It omits arena and bump. Among 18,816 packed functions,
95 whole-body groups and 52 exact scalar expression groups crossed
libraries. Allowing constant slots produced 68 expression templates
in 526 owners. Replaying those templates across all 17 crates matched
585 distinct crate/name pairs in 11 crates. The index stores the full
canonical key as well as a short digest. Replay checks the target,
compiler ID and MIR files against the supplied manifest and recomputes
typed expressions. It uses neither a cached proof verdict nor code.

The source scan can tentatively join only 350 owners by unique simple
name. Of those, 66 had a cross-library AST slot match. None of the
matched pairs shared a complete packed body or a tracked call-free
scalar expression. The join cannot resolve methods, expansion or source
locations reliably. The MIR index therefore stands on its own. These
overlapping counts do not establish a speedup or justify substitution.
