# SPDX-License-Identifier: Apache-2.0
from pathlib import Path
import sys
import tempfile
from measure import bodies, Index

source = """
fn a(x: u64) -> u64 { (x + 11) * (x + 11) }
fn b(x: u64) -> u64 { (x + 11) * (x + 11) }
fn c(x: u64) -> u64 { (x + 12) * (x + 12) }
fn d(y: u64) -> u64 { (y + 11) * (y + 11) }
fn f(x: u64, y: u64) -> u64 { (x + 11) * (y + 11) }
fn e(x: u64) -> u64 { (x + 11) - (x + 11) }
"""
with tempfile.TemporaryDirectory() as folder:
    path = Path(folder)/"test.rt"
    path.write_text(source)
    a, b, c, d, f, e = list(bodies(sys.argv[1], [path]))
    for row, holes, expected in [(b, (), True), (c, (), False), (c, (2,), True),
                                 (d, (2,), False), (d, (0, 2), True), (e, (0, 2), False)]:
        index = Index(holes, 4)
        index.add(a)
        assert index.covered == 0
        index.add(row)
        assert bool(index.whole) == expected
        assert index.covered <= index.total//2
        if row == e:
            assert index.parts > 0
    for row, expected in [(d, True), (f, False)]:
        index = Index((0, 2), 4, slots=True)
        index.add(a)
        index.add(row)
        assert bool(index.whole) == expected
    print("Matched duplicates, constants and names, retained operator differences")
