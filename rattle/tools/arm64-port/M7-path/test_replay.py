# SPDX-License-Identifier: Apache-2.0
"""Replay arguments must refer to the current checkout and proof cache."""
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from check import check_call_records, replay_arg


class CallTest(unittest.TestCase):
    def test_call(self):
        symbol = b"callee42"
        record = (b"caller00\x09app::main" + bytes.fromhex(
            "3a00000000000006000a0b000000060005050206020004050500031f000000040000")
            + symbol + bytes.fromhex("00020b00000001060029000000000000000d0000"))
        lib = symbol + b"\x0bmylib::next" + (56).to_bytes(4, "little") + bytes(56)
        verdict = record + lib
        check_call_records(record, lib, verdict)
        for invalid in (verdict + record, verdict[:-1], verdict.replace(b"caller00", b"caller01")):
            with self.assertRaisesRegex(ValueError, "verdict mismatch"):
                check_call_records(record, lib, invalid)
        for offset, reason in [(43, "target"), (60, "argument"), (59, "fixture")]:
            changed = bytearray(record)
            changed[9 + offset] ^= 1
            with self.assertRaisesRegex(ValueError, reason):
                check_call_records(bytes(changed), lib, bytes(changed) + lib)


class ReplayTest(unittest.TestCase):
    @patch.dict(os.environ, {
        "RATTLE_PROVE_KEY_CACHE": "/original/cache",
        "RATTLE_PROVE_CACHE": "/copy/cache",
        "RATTLE_PROVE_KEY_SOURCE": "/original",
        "RATTLE_SOURCE": "/current",
    }, clear=True)
    def test_copied_cache(self):
        self.assertEqual(replay_arg("/original/cache/crates/core.interface"),
                         str(Path("/copy/cache").resolve() / "crates/core.interface"))
        self.assertEqual(replay_arg("/original/library/core/src/lib.rt"),
                         str(Path("/current").resolve() / "library/core/src/lib.rt"))
        for arg in ("--feature", "std/linux-calls", "/original-other/file", "/work/out"):
            self.assertEqual(replay_arg(arg), arg)

    @patch.dict(os.environ, {}, clear=True)
    def test_plain_checkout(self):
        self.assertEqual(replay_arg("/original/file"), "/original/file")


if __name__ == "__main__":
    unittest.main()
