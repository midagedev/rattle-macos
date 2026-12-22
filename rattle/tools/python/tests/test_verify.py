# SPDX-License-Identifier: Apache-2.0
"""The prover accepts a true contract and rejects a false one.

The first run also checks the logic and proves `core`, which takes long and much disk, so this runs
only with RATTLE_NATIVE_PROVER_TESTS=1. RATTLE_PROVE_CACHE names the prover's cache.
"""

import os
import shutil
import tempfile
import unittest
from pathlib import Path

import support

import rattle_native

EXAMPLE = support.PACKAGE / "examples/bounds"


@unittest.skipUnless(
    os.environ.get("RATTLE_NATIVE_PROVER_TESTS") == "1", "slow: set RATTLE_NATIVE_PROVER_TESTS=1"
)
class Verify(unittest.TestCase):
    def build(self, source, name, **options):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name) / name
        shutil.copytree(EXAMPLE, folder)
        (folder / "src/lib.rt").write_text(source)
        return rattle_native.build(folder, deps=["core"], **options)

    def test_true_contract(self):
        built = rattle_native.build(EXAMPLE, deps=["core"], verify=True)
        module = built.load()
        self.assertTrue(built.proved and module.__rattle__["proved"])
        self.assertEqual(module.clamp(5, 10, 20), 10)
        self.assertIn("dylib and this module are not proved", module.clamp.__doc__)

    def test_false_contract(self):
        source = (EXAMPLE / "src/lib.rt").read_text()
        false = source.replace("result ≤ high", "result < high")
        self.assertNotEqual(false, source)
        # It builds without the prover, so the prover is what stops it.
        self.assertFalse(self.build(false, "loose").proved)
        with self.assertRaisesRegex(rattle_native.BuildError, r"goal returns-clause-below\b"):
            self.build(false, "wrong", verify=True)

    def test_out_of_bounds_index(self):
        source = (
            '#![total]\n#[unsafe(no_mangle)]\npub extern "C" fn first(data: &[u8]) -> u8 {\n'
            "    data[0]\n}\n"
        )
        with self.assertRaisesRegex(rattle_native.BuildError, "goal in_bounds-data"):
            self.build(source, "first", verify=True)


if __name__ == "__main__":
    unittest.main()
