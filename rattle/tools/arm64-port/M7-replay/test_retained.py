# SPDX-License-Identifier: Apache-2.0
"""Small parser controls for proof prefixes, skipping layers and manifest selection."""
from pathlib import Path
import tempfile
import unittest

from retained import load
from boundary import checksum


def u32(x):
    return x.to_bytes(4, 'little')


VERSION = b'1234567890abcdef'
MAGIC = b'rattle ' + VERSION
LABEL = b'\x04demo'
# A layer with a single named item and one byte of opaque payload.
LOW = b'\1abcdefgh\1x' + u32(1) + b'X\0'
HIGH = b'\0\1ijklmnop\1y' + u32(1) + b'Y'
SCHEME = (bytes(8) + LABEL + u32(1) + b'\1' + LABEL + b'\1' + LABEL +
          b'\1' + u32(0) + LABEL + b'\1' + bytes(8) + b'\1' + bytes(10) + b'\1')
# left_out, opaque_count, hidden_parts, headers, named, typing, typed_with,
# type_depth, then a nonempty scheme list and empty instance tables.
BETWEEN = (bytes(8) + u32(0) + b'\1' + u32(128) + u32(128) +
           b'\1' + SCHEME + bytes(6) + b'\1' + u32(0) + bytes(3))
HEADER = (MAGIC + b' proof\n' + (10).to_bytes(8, 'little') + bytes(2) + checksum(bytes(2)) +
          b'lib stamp\n\0' + bytes(8))
# Only model the consumed prefix. These bytes are not a valid theorem.
PREFIX = HEADER + b'\1' + LABEL + LOW + BETWEEN + LABEL + HIGH


class TestInputs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.manifest = self.root / 'objects.tsv'
        self.manifest.write_text(f'crate\tdemo\t{self.root}\nruntime\tstub\n')
        (self.root / 'demo.rto').write_bytes(MAGIC + b' object\n')
        self.typing = self.root / 'demo.typing'
        self.typing.write_bytes(PREFIX + bytes(8))

    def test_order_and_offsets(self):
        rows = load(self.root)
        self.assertEqual([x.data for x in rows], [HIGH, LOW])
        self.assertEqual([x.offset for x in rows], [PREFIX.index(HIGH), PREFIX.index(LOW)])

    def test_sliced(self):
        self.typing.rename(self.root / 'demo.theorem')
        self.typing.write_bytes(b'passed\n')
        self.assertEqual(load(self.root)[0].path.name, 'demo.theorem')
        self.typing.write_bytes(b'failed\n')
        with self.assertRaises(ValueError):
            load(self.root)

    def test_bad_prefixes(self):
        cases = {
            'version': PREFIX.replace(VERSION, b'0' * 16),
            'crate': PREFIX.replace(LABEL, b'\x04fake', 1),
            'ordinal': PREFIX.replace(BETWEEN, BETWEEN[:-7] + u32(3) + bytes(3)),
            'repeated ID': PREFIX.replace(b'ijklmnop', b'abcdefgh'),
            'truncated': PREFIX[:-1],
            'noncanonical': HEADER + b'\xff' + u32(1) + PREFIX[len(HEADER)+1:],
        }
        for name, data in cases.items():
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.typing.write_bytes(data + bytes(8))
                load(self.root)

    def test_tail_excluded(self):
        self.typing.write_bytes(PREFIX + (1).to_bytes(8, 'little'))
        with self.assertRaises(ValueError):
            load(self.root)

    def test_repeated_crate(self):
        self.manifest.write_text(f'crate\tdemo\t{self.root}\n' + self.manifest.read_text())
        with self.assertRaises(ValueError):
            load(self.root)


if __name__ == '__main__':
    unittest.main()
