# SPDX-License-Identifier: Apache-2.0
"""Exercise the optional dependency cache without a native compiler."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from prelude import Cache, artifacts


def touch(path, data="first"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data)
    return path


class PreludeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.compiler = self.base / "compiler"
        self.cache = self.base / "cache"
        self.lib = self.base / "library"
        self.logic = self.base / "logic"
        for file in ["sets", "logic.hashes", "checked/item"]:
            touch(self.logic / file)
        touch(self.base / "rattle")
        touch(self.compiler / "BUILD.bazel")
        touch(self.compiler / "base/src/lib.rt")
        touch(self.lib / "std.object.words")
        for item in artifacts("std"):
            touch(self.lib / item)
        self.index = 0
        self.rules = [(self.compiler / "base", "base", ["core"])]

    def stage(self):
        self.index += 1
        work = self.base / f"work-{self.index}"
        touch(work / "logic.hashes")
        touch(work / "checked/item")
        args = SimpleNamespace(compiler=self.base / "rattle", std=self.lib, logic=self.logic, work=work)
        dep = Cache(self.cache)
        found = dep.restore(args, {"std": self.lib}, self.compiler, self.rules)
        self.assertEqual(found, dep.reused)
        return dep, args

    def build(self):
        dep, args = self.stage()
        self.assertFalse(dep.reused)
        for item in artifacts("base"):
            touch(args.work / item)
        touch(args.work / "checked/result")
        touch(args.work / "mir.contracts")
        touch(args.work / "report.json")
        dep.publish(args)
        return self.cache / dep.identity

    def test_hit_excludes_program(self):
        self.build()
        dep, args = self.stage()
        self.assertTrue(dep.reused)
        self.assertTrue((args.work / "checked/result").is_file())
        self.assertTrue((args.work / "base.contracts").is_file())
        self.assertFalse((args.work / "mir.contracts").exists())
        self.assertFalse((args.work / "report.json").exists())

    def test_each_input_invalidates(self):
        self.build()
        for file in [self.base / "rattle", self.logic / "sets", self.logic / "checked/item",
                     self.lib / "std.contracts", self.lib / "std.interface", self.lib / "std.rtc",
                     self.compiler / "BUILD.bazel", self.compiler / "base/src/lib.rt"]:
            with self.subTest(file=file):
                touch(file, "other")
                self.assertFalse(self.stage()[0].reused)
                touch(file)

    def test_damaged_output_rejected_before_install(self):
        folder = self.build()
        touch(folder / "base.contracts", "other")
        dep, args = self.stage()
        self.assertFalse(dep.reused)
        self.assertFalse((args.work / "checked/result").exists())
        self.assertFalse((args.work / "base.contracts").exists())

    def test_missing_dependency_rejected(self):
        (self.build() / "base.rtc").unlink()
        self.assertFalse(self.stage()[0].reused)

    def test_input_changed_during_build(self):
        dep, args = self.stage()
        touch(self.lib / "std.rtc", "other")
        with self.assertRaisesRegex(ValueError, "changed during validation"):
            dep.publish(args)


if __name__ == "__main__":
    unittest.main()
