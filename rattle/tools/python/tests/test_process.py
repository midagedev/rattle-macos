# SPDX-License-Identifier: Apache-2.0
"""What a library does to its process: startup, fork, panic, exit and two libraries at once."""

import multiprocessing
import os
import signal
import unittest
from unittest import mock

import support

import rattle_native
from rattle_native import _platform, _runtime

LOAD = "import sys, importlib.util as u\n" + (
    "def load(path, name='kit'):\n"
    "    spec = u.spec_from_file_location(name, path)\n"
    "    module = u.module_from_spec(spec)\n"
    "    spec.loader.exec_module(module)\n"
    "    return module\n"
    "kit = load(sys.argv[1])\n"
)

QUIET = (
    "import ctypes, faulthandler, signal\n"
    "libc = ctypes.CDLL(None)\n"
    "libc.signal.argtypes = (ctypes.c_int, ctypes.c_void_p)\n"
    "libc.signal.restype = ctypes.c_void_p\n"
    "libc.signal(signal.SIGILL, ctypes.cast(libc._exit, ctypes.c_void_p))\n"
)
crashes = unittest.skipUnless(
    os.environ.get("RATTLE_NATIVE_CRASH_TESTS") == "1",
    "it crashes a child process, for which macOS shows a dialog: set RATTLE_NATIVE_CRASH_TESTS=1",
)


def _spawned(path):
    scope = {}
    exec(LOAD.replace("sys.argv[1]", repr(path)), scope)
    return scope["kit"].kit_pair(3).b


class Processes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kit = rattle_native.build(support.KIT)
        cls.multi = rattle_native.build(support.MULTI)

    def run_code(self, code, *more):
        return support.python(LOAD + code, self.kit.module_file, *more)

    def assertRuns(self, code, *more):
        done = self.run_code(code, *more)
        self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
        return done.stdout.strip()

    def test_the_runtime_starts_once(self):
        # Many threads make the first call. The C function is counted.
        out = self.assertRuns(
            "import threading\n"
            "from rattle_native import _runtime\n"
            "native = kit._library.native\n"
            "assert native.state == _runtime.NEW\n"
            "real, starts = native.start, []\n"
            "native.start = lambda: starts.append(1) or real()\n"
            "gate = threading.Barrier(16)\n"
            "got = []\n"
            "def first():\n"
            "    gate.wait(); got.append(kit.kit_pair(1).b)\n"
            "threads = [threading.Thread(target=first) for _ in range(16)]\n"
            "[t.start() for t in threads]; [t.join() for t in threads]\n"
            "again = load(sys.argv[1], 'again')\n"
            "again.kit_not(True)\n"
            "print(len(starts), got == [1000] * 16)\n"
        )
        self.assertEqual(out, "1 True")

    def test_a_failed_start_is_an_error(self):
        out = self.assertRuns(
            "from rattle_native import RattleError\n"
            "kit._library.native.start = lambda: 35\n"
            "for _ in range(2):\n"
            "    try:\n"
            "        kit.kit_not(True)\n"
            "    except RattleError as error:\n"
            "        print('start' in str(error))\n"
        )
        self.assertEqual(out.split(), ["True", "True"])

    def test_two_libraries(self):
        out = self.assertRuns(
            "top = load(sys.argv[2], 'top')\n"
            "with kit.kit_counter_new() as counter:\n"
            "    for i in range(5):\n"
            "        kit.kit_counter_push(counter, top.top_twice(i))\n"
            "    print(kit.kit_counter_sum(counter), top.base_increment(2**64 - 1))\n",
            self.multi.module_file,
        )
        self.assertEqual(out, "20 0")

    def test_two_versions_of_one_library(self):
        # Both dylibs have the same install name, and each module has to get its own.
        source = '#[unsafe(no_mangle)]\npub extern "C" fn answer() -> u32 {{\n    {}\n}}\n'
        first = rattle_native.build(source=source.format(1), name="answer").load()
        second = rattle_native.build(source=source.format(2), name="answer").load()
        self.assertEqual((first.answer(), second.answer()), (1, 2))

    def test_fork_after_the_first_call(self):
        out = self.assertRuns(
            "import os, gc\n"
            "from rattle_native import RattleError\n"
            "counter = kit.kit_counter_new()\n"
            "child = os.fork()\n"
            "if child == 0:\n"
            "    for call in (lambda: kit.kit_not(True), lambda: kit.kit_counter_sum(counter)):\n"
            "        try:\n"
            "            call()\n"
            "            os._exit(1)\n"
            "        except RattleError as error:\n"
            "            assert 'fork' in str(error)\n"
            "    counter.close()\n"
            "    del counter; gc.collect()\n"
            "    os._exit(7)\n"
            "print(os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]))\n"
            "print(kit.kit_counter_push(counter, 1))\n"
        )
        self.assertEqual(out.split(), ["7", "1"])

    def test_fork_during_a_call(self):
        # Another thread holds the handle's lock when the process is forked.
        out = self.assertRuns(
            "import os, threading, time\n"
            "counter = kit.kit_counter_new()\n"
            "stop = False\n"
            "def work():\n"
            "    while not stop: kit.kit_counter_push(counter, 1)\n"
            "thread = threading.Thread(target=work); thread.start()\n"
            "codes = set()\n"
            "for _ in range(10):\n"
            "    child = os.fork()\n"
            "    if child == 0:\n"
            "        counter.close(); os._exit(7)\n"
            "    codes.add(os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]))\n"
            "stop = True; thread.join()\n"
            "print(codes)\n",
        )
        self.assertEqual(out, "{7}")

    def test_fork_before_the_first_call(self):
        out = self.assertRuns(
            "import os\n"
            "child = os.fork()\n"
            "if child == 0:\n"
            "    os._exit(kit.kit_pair(2).b == 2000)\n"
            "print(os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]), kit.kit_pair(1).b)\n"
        )
        self.assertEqual(out, "1 1000")

    def test_multiprocessing_spawn(self):
        self.kit.load().kit_not(True)
        with multiprocessing.get_context("spawn").Pool(1) as pool:
            self.assertEqual(pool.apply(_spawned, (str(self.kit.module_file),)), 3000)

    def test_a_panic_cannot_be_caught(self):
        # The handler is C's _exit, so the status is the signal's number and macOS reports no crash.
        done = self.run_code(
            QUIET + "faulthandler.enable()\nprint(kit.kit_checked(3), flush=True)\n"
            "try:\n    kit.kit_checked(4)\nexcept BaseException:\n    print('caught', flush=True)\n"
            "finally:\n    print('finally', flush=True)\n"
        )
        self.assertEqual((done.returncode, done.stdout), (signal.SIGILL, "3\n"))
        self.assertIn("Current thread", done.stderr)

    @crashes
    def test_a_panic_ends_the_process(self):
        done = self.run_code("kit.kit_checked(4)\n")
        self.assertEqual(done.returncode, -signal.SIGILL)

    @crashes
    def test_a_stack_overflow_ends_the_process(self):
        done = self.run_code("kit.kit_depth(2**32 - 1)\n")
        self.assertIn(done.returncode, (-signal.SIGTRAP, -signal.SIGSEGV, -signal.SIGBUS))

    def test_exit_with_an_open_handle(self):
        self.assertEqual(self.assertRuns("c = kit.kit_counter_new()\nprint('end')\n"), "end")

    def test_a_newer_format_is_refused(self):
        with self.assertRaisesRegex(ImportError, "pip install --upgrade rattle-native"):
            _runtime.Library(__file__, "libkit.dylib", "kit", format=_runtime.FORMAT + 1)


class OtherSystems(unittest.TestCase):
    def test_import_says_what_works(self):
        for system, machine in (("linux", "x86_64"), ("darwin", "x86_64"), ("win32", "AMD64")):
            done = support.python(
                f"import sys, platform\nsys.platform = {system!r}\n"
                f"platform.machine = lambda: {machine!r}\nimport rattle_native\n"
            )
            with self.subTest(system):
                self.assertEqual(done.returncode, 1)
                last = done.stderr.strip().splitlines()[-1]
                self.assertIn("ImportError: rattle-native works only on Apple Silicon Macs", last)

    def test_this_system(self):
        with mock.patch("platform.machine", lambda: "x86_64"):
            self.assertIn("Rosetta", _platform.problem())
        self.assertIsNone(_platform.problem())


if not hasattr(os, "waitstatus_to_exitcode"):
    raise SystemExit("Python 3.9 or later is needed")

if __name__ == "__main__":
    unittest.main()
