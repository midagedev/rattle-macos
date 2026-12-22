# SPDX-License-Identifier: Apache-2.0
"""Building from Python: the cache, the sources, the import hook and the command."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import support

import rattle_native
from rattle_native import __main__ as command
from rattle_native import _build, _platform, _toolchain

ADD = """\
#[unsafe(no_mangle)]
pub extern "C" fn add(a: u32, b: u32) -> u32 {
    a.wrapping_add(b)
}
"""


class Building(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="with space ")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def compiles(self):
        """Count the runs of library.sh."""
        return mock.patch.object(_build, "_run_library", wraps=_build._run_library)

    def test_source_text_and_cache(self):
        cache = self.folder / "cache"
        with self.compiles() as runs:
            built = rattle_native.build(source=ADD, name="add", cache=cache)
            again = rattle_native.build(source=ADD, name="add", cache=cache)
            self.assertEqual(runs.call_count, 1)
            self.assertEqual(built.directory, again.directory)
            self.assertIs(built.load(), again.load())
            self.assertEqual(built.load().add(2**32 - 1, 2), 1)
            other = rattle_native.build(source=ADD + "// edited\n", name="add", cache=cache)
            self.assertEqual(runs.call_count, 2)
            self.assertNotEqual(built.directory, other.directory)
            newer = rattle_native.build(source=ADD, name="add", cache=cache, minimum_os="14.0")
            self.assertEqual((built.minimum_os, newer.minimum_os), ((13, 0), (14, 0)))
        # Nothing half made is left, and nobody else can write here.
        names = [p.name for p in (cache / "builds").iterdir()]
        self.assertEqual(len(names), 3)
        self.assertFalse([n for n in names if n.startswith("new-")])
        self.assertEqual(cache.stat().st_mode & 0o077, 0)

    def test_a_stale_store_lock_does_not_hang(self):
        cache = self.folder / "cache"
        rattle_native.build(source=ADD, name="add", cache=cache)
        store = next(cache.glob("store-*"))
        Path(f"{store}.lock").mkdir()
        rattle_native.build(source=ADD + "// again\n", name="add", cache=cache)

    def test_processes_race_for_one_build(self):
        code = (
            "import sys, rattle_native\n"
            "from rattle_native import _build\n"
            "real, runs = _build._run_library, []\n"
            "_build._run_library = lambda *a: runs.append(1) or real(*a)\n"
            "built = rattle_native.build(source=sys.argv[1], name='add', cache=sys.argv[2])\n"
            "print(len(runs), built.load().add(2, 3), built.directory.name)\n"
        )
        env = dict(os.environ)
        if not support.INSTALLED:
            env["PYTHONPATH"] = str(support.PACKAGE / "src")
        words = [sys.executable, "-c", code, ADD, str(self.folder / "cache")]
        running = [subprocess.Popen(words, env=env, stdout=subprocess.PIPE) for _ in range(6)]
        results = [p.communicate()[0].decode().split() for p in running]
        self.assertEqual([p.returncode for p in running], [0] * 6)
        self.assertEqual(sum(int(r[0]) for r in results), 1)
        self.assertEqual({tuple(r[1:]) for r in results}, {("5", results[0][2])})

    def test_paths(self):
        (self.folder / "one-file.rt").write_text(ADD)
        # A neighbour that doesn't compile is not part of a one-file crate.
        (self.folder / "broken.rt").write_text("fn (")
        built = rattle_native.build(self.folder / "one-file.rt")
        self.assertEqual((built.name, built.load().add(1, 2)), ("one_file", 3))
        self.assertEqual(rattle_native.build(support.KIT / "src/lib.rt").name, "kit")
        multi = rattle_native.build(str(support.MULTI))
        self.assertEqual((multi.name, multi.load().top_twice(1)), ("top", 3))

    def test_errors(self):
        for error, words in (
            (TypeError, {}),
            (TypeError, {"path": "x.rt", "source": ADD}),
            (TypeError, {"source": ADD}),
            (TypeError, {"source": ADD, "name": "add", "deps": "std"}),
            (ValueError, {"source": ADD, "name": "std"}),
            (ValueError, {"source": ADD, "name": "a b"}),
            (ValueError, {"source": ADD, "name": "add", "minimum_os": "12.0"}),
            (ValueError, {"source": ADD, "name": "add", "minimum_os": "new"}),
            (ValueError, {"path": "x.txt"}),
            (FileNotFoundError, {"path": self.folder}),
            (FileNotFoundError, {"path": self.folder / "none.rt"}),
        ):
            with self.subTest(words), self.assertRaises(error):
                rattle_native.build(**words)

    def test_compile_error_names_the_source(self):
        path = self.folder / "bad.rt"
        path.write_text(ADD.replace("a.wrapping_add(b)", "missing"))
        with self.assertRaises(rattle_native.BuildError) as caught:
            rattle_native.build(path)
        self.assertIn("missing", str(caught.exception))
        self.assertIn("bad.rt", str(caught.exception))
        with self.assertRaises(rattle_native.BuildError) as caught:  # now from the store
            rattle_native.build(path)
        self.assertIn(f"{path}:3:5", str(caught.exception))
        with self.assertRaisesRegex(rattle_native.BuildError, "isn't bound"):
            rattle_native.build(
                source='#[unsafe(no_mangle)]\npub extern "C" fn f(a: &[u8; 4]) -> u8 { a[0] }\n',
                name="array",
            )

    def test_deployment_target_of_the_environment(self):
        with mock.patch.dict(os.environ, MACOSX_DEPLOYMENT_TARGET="11.0"):
            self.assertEqual(_platform.target_version(), "13.0")
        with mock.patch.dict(os.environ, MACOSX_DEPLOYMENT_TARGET="15.2"):
            self.assertEqual(_platform.target_version(), "15.2")

    def test_the_library_says_what_we_say(self):
        library = str(rattle_native.build(support.KIT).library)
        shown = subprocess.check_output(["vtool", "-show-build", library]).decode()
        self.assertIn("minos 13.0", shown)
        text = Path(library).read_bytes()
        self.assertNotIn(str(Path.home()).encode(), text)
        self.assertNotIn(b"/private/", text)

    def test_import_hook(self):
        (self.folder / "hooked.rt").write_text(ADD)
        with mock.patch.object(sys, "path", [str(self.folder), *sys.path]):
            with self.assertRaises(ImportError):
                import hooked
            rattle_native.install_import_hook()
            self.addCleanup(rattle_native.uninstall_import_hook)
            self.addCleanup(sys.modules.pop, "hooked", None)
            import hooked

            self.assertEqual(hooked.add(20, 22), 42)
            self.assertEqual(hooked.__spec__.origin, str(self.folder / "hooked.rt"))

    def test_command(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            path = str(support.KIT)
            self.assertEqual(command.main(["build", path, "-o", str(self.folder / "o")]), 0)
            self.assertEqual(command.main(["build", str(self.folder / "none.rt")]), 1)
            self.assertEqual(command.main(["new", str(self.folder / "my-demo")]), 0)
            self.assertEqual(command.main(["new", str(self.folder / "my-demo")]), 1)
        made = sorted(p.name for p in (self.folder / "o").iterdir())
        self.assertEqual(made, ["kit.py", "kit.pyi", "libkit.dylib"])
        self.assertTrue((self.folder / "my-demo/rattle/my_demo/src/lib.rt").is_file())

    def test_verify_uses_the_prover(self):
        # The real prover is slow: test_verify.py runs it. This checks what it is asked.
        real, commands = subprocess.run, []

        def run(words, **options):
            if "--prove" not in words:
                return real(words, **options)
            commands.append(words)
            return subprocess.CompletedProcess(words, 1, b"a proof failed")

        with mock.patch.object(_build.subprocess, "run", run):
            with self.assertRaisesRegex(rattle_native.BuildError, "a proof failed"):
                rattle_native.build(source=ADD + "// p\n", name="add", verify=True)
        self.assertEqual(len(commands), 1)


class Doctor(unittest.TestCase):
    def test_ready(self):
        self.assertFalse([f for f in _toolchain.doctor() if not f.ok and not f.optional])

    def test_missing_tools(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("RATTLE_", "RUSTC"))}
        env["PATH"] = "/usr/bin:/bin"
        with mock.patch.dict(os.environ, env, clear=True):
            missing = {f.name: f.text for f in _toolchain.doctor() if not f.ok}
            with self.assertRaisesRegex(rattle_native.ToolError, "brew install"):
                rattle_native.build(source=ADD, name="add")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(command.main(["doctor"]), 1)
        self.assertIn("brew install punnerud/rattle/rattle-macos", missing["rattle"])
        self.assertIn("brew install rust", missing["rustc"])
        self.assertIn("MISSING rattle", out.getvalue())

    def test_another_compilers_library_is_not_used(self):
        with tempfile.TemporaryDirectory() as folder:
            manifest = {"format": 1, "target": "aarch64-macos", "rattle_sha256": "0" * 64}
            (Path(folder) / "MANIFEST.json").write_text(json.dumps(manifest))
            with mock.patch.dict(os.environ, RATTLE_LIB=folder):
                self.assertFalse(_toolchain.bundle_matches(_toolchain.find()))


if __name__ == "__main__":
    unittest.main()
