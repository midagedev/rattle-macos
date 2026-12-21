# SPDX-License-Identifier: Apache-2.0
"""Negative controls for the incremental trace checker."""
import unittest
from check import verify, verify_dependencies


class Trace(unittest.TestCase):
    def test_mutations(self):
        edit = 'revision true\n'
        cold = edit + 'mir 1 sample::f0\nmir 2 sample::f1\n'
        unchanged = cold.replace('true', 'false')
        hit = edit + 'mir 2 sample::f1\n'
        start = cold + unchanged
        valid = start + edit + hit + hit
        self.assertEqual(verify(valid, 2)[0], [(2, 2), (0, 0), (1, 1), (1, 1)])
        for trace in (start + hit * 3, start + edit * 2 + hit, start + edit + cold + hit,
                      start + edit + hit + edit, hit + unchanged + edit + hit * 2,
                      start + edit + hit.replace('f1', 'f0') + hit,
                      valid.replace('false', 'true'), cold + 'revision false\n' + edit + hit * 2):
            with self.assertRaises(ValueError):
                verify(trace, 2)

    def test_dependency_mutations(self):
        edit = 'revision true\n'
        callee = 'mir 1 sample::callee\n'
        caller = 'mir 2 sample::caller\n'
        other = 'mir 3 sample::other\n'
        error = 'error 86 Types("expected `u32`, found `u64`")\n'
        cold = edit + callee + caller + other
        body = edit + callee
        invalid = edit + error + callee + 'mir 2\n'
        repair = edit + caller
        restore = edit + callee + caller
        valid = cold + body + invalid + repair + restore
        verify_dependencies(valid)
        for trace in (valid.replace(error, ''), valid.replace('86', '85'),
                      valid.replace('u32', 'u16'), valid.replace('mir 2\n', caller),
                      valid.replace('mir 2\n', ''), valid.replace(error, error + other),
                      cold + body + caller + invalid + repair + restore,
                      cold + body + invalid + edit + restore, valid + other):
            with self.assertRaises(ValueError):
                verify_dependencies(trace)


if __name__ == '__main__':
    unittest.main()
