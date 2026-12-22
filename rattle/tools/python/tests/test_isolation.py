# SPDX-License-Identifier: Apache-2.0
"""Calls in a worker process: the same results and errors, and a worker that ends."""

import contextlib
import gc
import os
import signal
import sys
import tempfile
import threading
import time
import unittest
from multiprocessing import shared_memory

import support

import rattle_native
from rattle_native import Isolation, RattleCrashed, RattlePanic, _isolation


def child(module):
    return module._library.native.workers[0].process


class Isolated(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kit = rattle_native.build(support.KIT)
        cls.panics = rattle_native.build(support.PANICS)
        cls.types = rattle_native.build(support.TYPES)

    def load(self, build, **settings):
        module = rattle_native.isolated(build, Isolation(**settings))
        self.addCleanup(module.__exit__)
        return module

    def test_all_calls_as_in_process(self):
        # test_calls again, with only the environment changed.
        done = support.run_tests("test_calls", RATTLE_NATIVE_ISOLATED="1")
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_off_means_that_nothing_is_there(self):
        code = support.LOAD + (
            "assert kit.kit_not(True) is False\n"
            "from rattle_native import RattleCrashed, _runtime\n"
            "assert type(kit._library) is _runtime.Library\n"
            "loaded = [m for m in sys.modules if 'multiprocessing' in m or '_isolation' in m]\n"
            "assert not loaded, loaded\n"
        )
        done = support.python(code, self.kit.module_file)
        self.assertEqual((done.returncode, done.stderr), (0, ""))

    def test_the_variable_names_modules(self):
        code = support.LOAD + (
            "top = load(sys.argv[2], 'top')\n"
            "print(type(kit._library).__name__, type(top._library).__name__, top.top_twice(4))\n"
        )
        top = rattle_native.build(support.MULTI)
        env = {"RATTLE_NATIVE_ISOLATED": "other, top"}
        done = support.python(code, self.kit.module_file, top.module_file, env=env)
        self.assertEqual(done.stdout, "Library IsolatedLibrary 6\n", done.stderr)

    def test_a_script_without_a_main_guard(self):
        code = support.LOAD + "print(kit.kit_pair(3).b)\n"
        done = support.python(code, self.kit.module_file, env={"RATTLE_NATIVE_ISOLATED": "1"})
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "3000\n", ""))

    def test_ways_to_name_the_module(self):
        plain = self.kit.load()
        sys.modules["kit_by_name"] = plain
        self.addCleanup(sys.modules.pop, "kit_by_name")
        for target in (self.kit, self.kit.module_file, str(self.kit.module_file), "kit_by_name"):
            with self.subTest(str(target)), rattle_native.isolated(target) as module:
                self.assertEqual(module.kit_pair(2).b, 2000)
                self.assertNotEqual(child(module).pid, os.getpid())
        self.assertIs(type(plain._library), rattle_native._runtime.Library)
        with self.assertRaises(TypeError):
            rattle_native.isolated("json")
        with self.assertRaises(ModuleNotFoundError):
            rattle_native.isolated("no_such_module")
        with self.assertRaises(TypeError):
            rattle_native.isolated(self.kit, 5)
        with self.assertRaises(ValueError):
            Isolation(timeout=0)

    def test_with_the_import_hook(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "hooked.rt"), "w") as file:
                file.write('#[unsafe(no_mangle)]\npub extern "C" fn five() -> u32 { 5 }\n')
            sys.path.insert(0, folder)
            rattle_native.install_import_hook()
            try:
                with rattle_native.isolated("hooked") as module:
                    self.assertEqual(module.five(), 5)
                self.assertNotIn("hooked", sys.modules)
            finally:
                rattle_native.uninstall_import_hook()
                sys.path.remove(folder)

    def test_a_function_whose_name_is_a_keyword(self):
        source = '#[unsafe(no_mangle)]\npub extern "C" fn pass() -> u32 { 5 }\n'
        module = self.load(rattle_native.build(source=source, name="words"))
        self.assertEqual(module.pass_(), 5)

    def test_one_worker_for_many_calls_and_none_after(self):
        with rattle_native.isolated(self.kit) as kit:
            kit.kit_not(True)
            process = child(kit)
            kit.kit_not(True)
            self.assertIs(child(kit), process)
        self.assertIsNotNone(process.returncode)
        with self.assertRaisesRegex(rattle_native.RattleError, "closed"):
            kit.kit_not(True)

    def test_a_killed_worker(self):
        panics = self.load(self.panics)
        meter = panics.meter_new(5)
        first = child(panics)
        killer = threading.Timer(0.3, first.kill)
        killer.start()
        with self.assertRaises(RattleCrashed) as caught:
            panics.rest(20000)
        error = caught.exception
        self.assertEqual(
            (error.signal, error.exitcode, error.timed_out), (signal.SIGKILL, None, False)
        )
        self.assertIn("rest(): the worker ended with SIGKILL", str(error))
        self.assertEqual(panics.divide(6, 2), 3)
        self.assertNotEqual(child(panics).pid, first.pid)
        with self.assertRaisesRegex(RattleCrashed, "lost with its worker"):
            panics.meter_step(meter)
        meter.close()
        self.assertTrue(meter.closed)
        self.assertEqual(panics.divide(6, 2), 3)

    def test_a_worker_that_was_killed_between_calls(self):
        panics = self.load(self.panics)
        panics.divide(1, 1)
        child(panics).kill()
        child(panics).wait()
        # The call may have been the reason, for all that anyone knows, so it isn't made again.
        with self.assertRaises(RattleCrashed):
            panics.divide(1, 1)
        self.assertEqual(panics.divide(1, 1), 1)

    def test_a_library_that_exits(self):
        with self.assertRaises(RattleCrashed) as caught:
            self.load(self.panics).leave(3)
        self.assertEqual((caught.exception.signal, caught.exception.exitcode), (None, 3))

    def test_a_timeout(self):
        panics = self.load(self.panics, timeout=0.3)
        self.assertEqual(panics.rest(1), 1)
        process = child(panics)
        start = time.monotonic()
        with self.assertRaises(RattleCrashed) as caught:
            panics.rest(20000)
        self.assertLess(time.monotonic() - start, 5)
        self.assertTrue(caught.exception.timed_out)
        self.assertIsNotNone(process.returncode)
        self.assertEqual(panics.rest(1), 1)

    def test_a_panic(self):
        panics = self.load(self.panics)
        meter = panics.meter_new(1)
        panics.meter_step(meter)
        data = bytearray(b"abc")
        with self.assertRaisesRegex(RattlePanic, "index out of bounds") as caught:
            panics.sum_from(data, 9)
        self.assertFalse(caught.exception.refused)
        data.append(1)
        # A new worker has a new library. The old one's handles are gone.
        self.assertEqual(panics.divide(4, 2), 2)
        with self.assertRaises(RattlePanic) as caught:
            panics.meter_step(meter)
        self.assertTrue(caught.exception.refused)

    def test_an_argument_that_is_refused_starts_nothing(self):
        types = self.load(self.types)
        with self.assertRaises(OverflowError):
            types.echo_u8(256)
        self.assertIsNone(types._library.native.workers[0])
        with self.assertRaisesRegex(NotImplementedError, "raw pointer"):
            types.peek(1)

    def test_handles_from_other_threads_and_the_collector(self):
        kit = self.load(self.kit)

        def work():
            for number in range(40):
                counter = kit.kit_counter_new()
                kit.kit_counter_push(counter, number)
                self.assertEqual(kit.kit_counter_sum(counter), number)
                if number % 2:
                    counter.close()

        threads = [threading.Thread(target=work) for _ in range(6)]
        with self.assertNoThreadErrors():
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        gc.collect()
        kit.kit_not(True)
        self.assertFalse(kit._library.native.unfreed)
        self.assertFalse(kit._library.native.live)

    @contextlib.contextmanager
    def assertNoThreadErrors(self):
        errors = []
        old, threading.excepthook = threading.excepthook, errors.append
        try:
            yield
        finally:
            threading.excepthook = old
        self.assertEqual(errors, [])

    def test_an_interrupted_call(self):
        # The answer to the interrupted call must not become the answer to the next one.
        panics = self.load(self.panics)
        panics.rest(1)
        old = signal.signal(signal.SIGALRM, self.interrupt)
        self.addCleanup(signal.signal, signal.SIGALRM, old)
        signal.setitimer(signal.ITIMER_REAL, 0.2)
        with self.assertRaises(KeyboardInterrupt):
            panics.rest(700)
        self.assertEqual(panics.rest(5), 5)

    @staticmethod
    def interrupt(*_):
        raise KeyboardInterrupt

    def test_fork(self):
        code = support.LOAD + (
            "import os, gc\n"
            "counter = kit.kit_counter_new()\n"
            "kit.kit_counter_push(counter, 4)\n"
            "process = os.fork()\n"
            "if not process:\n"
            "    assert kit.kit_pair(2).b == 2000\n"
            "    counter.close()\n"
            "    kit._library.native.close()\n"
            "    os._exit(7)\n"
            "assert os.waitstatus_to_exitcode(os.waitpid(process, 0)[1]) == 7\n"
            "print(kit.kit_counter_sum(counter))\n"
        )
        done = support.python(code, self.kit.module_file, env={"RATTLE_NATIVE_ISOLATED": "1"})
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "4\n", ""))

    def test_the_worker_ends_with_its_caller(self):
        code = support.LOAD + (
            "import os\n"
            "kit.kit_not(True)\n"
            "print(kit._library.native.workers[0].process.pid, flush=True)\n"
            "if len(sys.argv) > 2: os.kill(os.getpid(), 9)\n"
        )
        for more in ((), ("killed",)):
            done = support.python(
                code, self.kit.module_file, *more, env={"RATTLE_NATIVE_ISOLATED": "1"}
            )
            with self.subTest(more):
                self.assertEqual(done.stderr, "")
                self.assertTrue(gone(int(done.stdout)))

    def test_a_worker_that_does_not_start(self):
        old, _isolation.START = _isolation.START, "import sys; sys.exit(5)"
        try:
            with self.assertRaisesRegex(rattle_native.RattleError, "didn't start: exit code 5"):
                self.load(self.kit).kit_not(True)
        finally:
            _isolation.START = old

    def test_no_shared_memory_is_left(self):
        code = support.LOAD.replace("'kit'", "'panics'").replace("kit = ", "panics = ") + (
            "import os, threading, time\n"
            "from rattle_native import _isolation as i\n"
            "class Named(i.SharedMemory):\n"
            "    def __init__(self, *args, **more):\n"
            "        super().__init__(*args, **more)\n"
            "        print(self.name, flush=True)\n"
            "i.SharedMemory = Named\n"
            "how, data = sys.argv[2], bytes(3_000_000)\n"
            "pool = panics._library.native\n"
            "def later():\n"
            "    while not (pool.workers[0] and pool.workers[0].block): time.sleep(0.01)\n"
            "    time.sleep(0.5)\n"
            "    os.kill(os.getpid() if how == 'caller' else pool.workers[0].process.pid, 9)\n"
            "if how == 'end':\n"
            "    panics.rest_with(data, 0)\n"
            "    panics.rest_with(data * 2, 0)\n"
            "else:\n"
            "    threading.Thread(target=later).start()\n"
            "    try: panics.rest_with(data, 5000)\n"
            "    except i.RattleCrashed: pass\n"
        )
        for how, blocks in (("end", 2), ("worker", 1), ("caller", 1)):
            with self.subTest(how):
                done = support.python(
                    code, self.panics.module_file, how, env={"RATTLE_NATIVE_ISOLATED": "1"}
                )
                names = done.stdout.split()
                self.assertEqual(len(names), blocks, done.stderr)
                if how != "caller":  # then the standard library's tracker removes it, and says so
                    self.assertEqual(done.stderr, "")
                self.assertTrue(all(map(is_removed, names)))

    @support.crashes
    def test_real_crashes(self):
        panics = self.load(self.panics)
        for call, number in (
            (lambda: panics.dig(2**40), signal.SIGTRAP),
            (lambda: panics.panic_elsewhere(), signal.SIGILL),
            (lambda: panics.touch(8), signal.SIGSEGV),
        ):
            with self.subTest(number.name):
                with self.assertRaises(RattleCrashed) as caught:
                    call()
                self.assertEqual(caught.exception.signal, number)
                self.assertEqual(panics.divide(9, 3), 3)


def is_removed(name):
    for _ in range(1000):
        try:
            memory = shared_memory.SharedMemory(name)
        except FileNotFoundError:
            return True
        memory.close()
        time.sleep(0.02)
    return False


def gone(pid):
    for _ in range(1000):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.02)
    return False


if __name__ == "__main__":
    unittest.main()
