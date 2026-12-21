# SPDX-License-Identifier: Apache-2.0
"""Negative controls for the incremental trace checker."""
import unittest
from check import verify


class Trace(unittest.TestCase):
    def test_mutations(self):
        edit = 'revision true\n'
        cold = edit + 'mir sample::f0\nmir sample::f1\n'
        unchanged = cold.replace('true', 'false')
        hit = edit + 'mir sample::f1\n'
        start = cold + unchanged
        valid = start + edit + hit + hit
        self.assertEqual(verify(valid, 2)[0], [(2, 2), (0, 0), (1, 1), (1, 1)])
        for trace in (start + hit * 3, start + edit * 2 + hit, start + edit + cold + hit,
                      start + edit + hit + edit, hit + unchanged + edit + hit * 2,
                      start + edit + hit.replace('f1', 'f0') + hit,
                      valid.replace('false', 'true'), cold + 'revision false\n' + edit + hit * 2):
            with self.assertRaises(ValueError):
                verify(trace, 2)


if __name__ == '__main__':
    unittest.main()
