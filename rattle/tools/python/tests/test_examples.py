# SPDX-License-Identifier: Apache-2.0
"""The examples do what they say."""

import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

import support

import rattle_native

EXAMPLES = support.PACKAGE / "examples"


class Examples(unittest.TestCase):
    def test_bounds(self):
        spec = importlib.util.spec_from_file_location("bounds_example", EXAMPLES / "bounds.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            module.main()
        self.assertEqual(out.getvalue().splitlines()[0], "[10, 15, 20]")
        self.assertIn("out of range for u32", out.getvalue())

    def test_checksums(self):
        with tempfile.TemporaryDirectory() as folder:
            package = Path(folder) / "checksums"
            built = rattle_native.build(EXAMPLES / "checksums/rattle/checksums")
            built.copy_to(package, "_rattle")
            source = EXAMPLES / "checksums/src/checksums/__init__.py"
            (package / "__init__.py").write_text(source.read_text())
            with mock.patch.object(sys, "path", [folder, *sys.path]):
                import checksums
            for data in (b"", b"123456789", bytearray(os.urandom(100_000))):
                self.assertEqual(checksums.crc32(data), zlib.crc32(data))
            data = os.urandom(200_001)
            (package / "data").write_bytes(data)
            self.assertEqual(checksums.crc32_file(package / "data"), zlib.crc32(data))


if __name__ == "__main__":
    unittest.main()
