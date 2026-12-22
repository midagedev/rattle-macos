# Shorter straight-line O3 leaves

`tidy.rt` runs last in native O3 selection, before the frame adapter. For a
leaf without branches it forwards register copies, removes results and
comparisons that nobody reads, and computes the result in X0. A leaf with a
word that `form` doesn't know is left alone.

    python3 -B M6-tidy/check.py

This compares 600 random leaves and four real ones with their shortened
versions on the CPU, 200 register files each. It also makes six wrong changes to the
pass and requires that the comparison catches each. `RATTLE_MAC` picks the
compiler that builds the pass for the test.

The pass itself has no proof. `M7-straightline` checks its output for each
supported leaf instead.
