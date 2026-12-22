# SPDX-License-Identifier: Apache-2.0
"""The prover accepts a true contract and rejects a false one.

The first run also checks the logic and proves `core`, which takes long and much disk, so this runs
only with RATTLE_NATIVE_PROVER_TESTS=1. RATTLE_PROVE_CACHE names the prover's cache.
"""

import os
import unittest

import support

import rattle_native

SOURCE = (support.PACKAGE / "examples/bounds.rt").read_text()


@unittest.skipUnless(
    os.environ.get("RATTLE_NATIVE_PROVER_TESTS") == "1", "slow: set RATTLE_NATIVE_PROVER_TESTS=1"
)
class Verify(unittest.TestCase):
    def test_true_contract(self):
        built = rattle_native.build(source=SOURCE, name="bounds", deps=["core"], verify=True)
        module = built.load()
        self.assertTrue(built.proved and module.__rattle__["proved"])
        self.assertEqual(module.clamp(5, 10, 20), 10)
        self.assertIn("dylib and this module are not proved", module.clamp.__doc__)

    def test_false_contract(self):
        false = SOURCE.replace("result ≤ high.now", "result < high.now")
        self.assertNotEqual(false, SOURCE)
        # It builds without the prover, so the prover is what stops it.
        self.assertFalse(rattle_native.build(source=false, name="bounds", deps=["core"]).proved)
        with self.assertRaisesRegex(rattle_native.BuildError, "a proof failed"):
            rattle_native.build(source=false, name="bounds", deps=["core"], verify=True)

    def test_out_of_bounds_index(self):
        source = (
            '#![total]\n#[unsafe(no_mangle)]\npub extern "C" fn first(data: &[u8]) -> u8 {\n'
            "    data[0]\n}\n"
        )
        with self.assertRaisesRegex(rattle_native.BuildError, "a proof failed"):
            rattle_native.build(source=source, name="first", deps=["core"], verify=True)


if __name__ == "__main__":
    unittest.main()
