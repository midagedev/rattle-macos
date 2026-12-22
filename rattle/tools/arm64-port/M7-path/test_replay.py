# SPDX-License-Identifier: Apache-2.0
"""Replay arguments must refer to the current checkout and proof cache."""
import hashlib
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from check import check_call_records, check_validation, replay_arg


class ReportTest(unittest.TestCase):
    def test_scope_and_files(self):
        image = hashlib.sha256(b"p").hexdigest()
        verdict = hashlib.sha256(b"mir").hexdigest()
        report = dict(executable_sha256=image, verdict_sha256=verdict, relink=dict(sha256=image),
                      framed_functions=2, framed_declarations=1,
                      wire_checks=dict(verdict_sha256=verdict, records=3, functions=2, declarations=1),
                      entry=dict(name="app::main", result=42, darwin_stack_suffix=False,
                                 quoted_verdict=True, object_layout=True, object_recipes=True),
                      native_compiler_sha256=image,
                      verdict_modules={"Program.oantt": image, "Quoted-app.oantt": image},
                      verdict_replay=dict(mir_sha256=verdict, compiler_sha256=image,
                                          program_sha256=image, module_count=2,
                                          selected_tags=dict.fromkeys([
                                              "entry-table", "entry-function", "entry-contract",
                                              "leaf-table", "leaf-function", "leaf-contract",
                                              "guarantee", "claim", "ensures"], image)),
                      functions=[dict(name="mylib::next", pos=7)],
                      crates=[dict(name="mylib", positions=[7])],
                      proof_artifacts=dict.fromkeys(["VTyped", "VCrates", "VReplay", "VParsed",
                                                     "VObjectCall", "VObjectIndex", "VObjectChecks", "VPreserve",
                                                     "VStartup", "VStartupMemory", "VVerdictLink",
                                                     "VUniqueOne", "VUniqueResults", "VObjectLayout",
                                                     "VObjectRecipes"], image))
        check_validation(report, b"p", b"mir")
        for key, value in (("executable_sha256", verdict), ("verdict_sha256", image),
                           ("framed_functions", 1), ("framed_declarations", 2),
                           ("functions", []), ("crates", []), ("proof_artifacts", {}),
                           ("verdict_modules", {}), ("verdict_replay", {}),
                           ("verdict_replay", dict(report["verdict_replay"], module_count=1)),
                           ("verdict_replay", dict(report["verdict_replay"], selected_tags={})),
                           ("verdict_replay", dict(report["verdict_replay"], program_sha256=verdict)),
                           ("verdict_replay", dict(report["verdict_replay"], mir_sha256=image)),
                           ("entry", dict(report["entry"], quoted_verdict=False)),
                           ("entry", dict(report["entry"], object_recipes=False)),
                           ("entry", dict(report["entry"], darwin_stack_policy=True)),
                           ("entry", dict(report["entry"], startup_stubs=True)),
                           ("entry", dict(report["entry"], result=41)),
                           ("entry", dict(report["entry"], darwin_stack_suffix=True))):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_validation(dict(report, **{key: value}), b"p", b"mir")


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
