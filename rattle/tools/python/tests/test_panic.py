# SPDX-License-Identifier: Apache-2.0
"""RattlePanic: what a panic does to its library, to other calls and to the process."""

import signal
import unittest

import support

import rattle_native

CODE = (
    support.LOAD.replace("'kit'", "'panics'").replace("kit = ", "panics = ")
    + "import gc, threading, time\n"
    + "from rattle_native import RattlePanic\n"
    + "def caught(function, *arguments):\n"
    + "    try:\n"
    + "        function(*arguments)\n"
    + "    except RattlePanic as error:\n"
    + "        return error\n"
    + "    raise AssertionError('no panic')\n"
)


class Panics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panics = rattle_native.build(support.PANICS)

    def run_code(self, code, *more):
        return support.python(CODE + code, self.panics.module_file, *more)

    def assertRuns(self, code, *more):
        done = self.run_code(code, *more)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done

    def test_a_panic_is_an_exception_and_ends_the_library(self):
        done = self.assertRuns(
            "assert panics.divide(6, 3) == 2\n"
            "error = caught(panics.divide, 6, 0)\n"
            "print(error)\n"
            "assert not error.refused and isinstance(error, RuntimeError)\n"
            "error = caught(panics.divide, 6, 3)\n"
            "assert error.refused\n"
            "print(error)\n"
        )
        lines = done.stdout.splitlines()
        self.assertRegex(lines[0], r"^panicked at panics/src/lib\.rt:\d+:\d+:$")
        self.assertEqual(lines[1], "attempt to divide by zero")
        self.assertIn("libpanics.dylib can't be used after an earlier panic", lines[2])
        self.assertIn("attempt to divide by zero", done.stderr)

    def test_kinds_of_panic(self):
        for call, text in (
            ("panics.complain, 5", "the number is 5"),
            ("panics.sum_from, b'abc', 3", "index out of bounds"),
            ("panics.give_up", "it panicked without a message"),
        ):
            with self.subTest(call):
                self.assertIn(text, self.assertRuns(f"print(caught({call}))\n").stdout)

    def test_a_crate_whose_panics_print_nothing(self):
        source = '#[unsafe(no_mangle)]\npub extern "C" fn f(a: u8) { if a > 1 { panic!("no") } }\n'
        module = rattle_native.build(source=source, name="silent").load()
        module.f(1)
        with self.assertRaisesRegex(rattle_native.RattlePanic, "it panicked without a message"):
            module.f(2)

    def test_a_handle(self):
        done = self.assertRuns(
            "used, other = panics.meter_new(1), panics.meter_new(1)\n"
            "print(panics.meter_step(used), 'past the limit of 1' in str(caught(panics.meter_step, used)))\n"
            "assert caught(panics.meter_step, other).refused\n"
            "assert caught(panics.meter_new, 1).refused\n"
            "assert caught(panics.meter_free, other).refused\n"
            "assert caught(other.release).refused\n"
            "assert caught(lambda: other.address).refused\n"
            "used.close()\n"
            "assert caught(other.__enter__).refused\n"
            "del used, other\n"
            "gc.collect()\n"
        )
        self.assertEqual(done.stdout, "1 True\n")
        self.assertNotIn("Exception ignored", done.stderr)

    def test_a_with_block_and_a_live_handle_at_exit(self):
        done = self.assertRuns(
            "live = panics.meter_new(9)\n"
            "try:\n"
            "    with panics.meter_new(0) as meter:\n"
            "        panics.meter_step(meter)\n"
            "except RattlePanic as error:\n"
            "    print('the limit' in str(error), error.refused)\n"
        )
        self.assertEqual(done.stdout, "True False\n")
        self.assertNotIn("Exception ignored", done.stderr)

    def test_a_worker_thread_panics(self):
        self.assertRuns(
            "got = []\n"
            "assert panics.divide(4, 2) == 2\n"
            "thread = threading.Thread(target=lambda: got.append(caught(panics.complain, 1)))\n"
            "thread.start(); thread.join()\n"
            "assert not got[0].refused\n"
            "assert caught(panics.divide, 4, 2).refused\n"
        )

    def test_other_calls_that_have_begun(self):
        # One holds a lock and panics. The next waits for it. The third sleeps, and gives up or ends.
        self.assertRuns(
            "got = {}\n"
            "def run(name, function, *arguments):\n"
            "    try:\n"
            "        got[name] = function(*arguments)\n"
            "    except RattlePanic as error:\n"
            "        got[name] = error\n"
            "def start(*arguments):\n"
            "    thread = threading.Thread(target=run, args=arguments)\n"
            "    thread.start()\n"
            "    return thread\n"
            "threads = [start('panic', panics.panic_with_lock, 400)]\n"
            "time.sleep(0.1)\n"
            "threads += [start('lock', panics.take_lock), start('rest', panics.rest, 600)]\n"
            "for thread in threads:\n"
            "    thread.join(20)\n"
            "    assert not thread.is_alive()\n"
            "assert not got['panic'].refused and got['lock'].refused\n"
            "assert got['rest'] == 600 or got['rest'].refused\n"
        )

    def test_what_the_call_borrowed_stays(self):
        self.assertRuns(
            "data = bytearray(b'abc')\n"
            "caught(panics.sum_from, data, 7)\n"
            "try:\n"
            "    data.append(1)\n"
            "except BufferError:\n"
            "    pass\n"
            "else:\n"
            "    raise AssertionError('the buffer was let go')\n"
            "other = bytearray(b'abc')\n"
            "caught(panics.sum_from, other, 0)\n"
            "other.append(1)\n"
        )

    def test_another_library_goes_on(self):
        kit = rattle_native.build(support.KIT)
        self.assertRuns(
            "kit = load(sys.argv[2])\n"
            "with kit.kit_counter_new() as counter:\n"
            "    kit.kit_counter_push(counter, 5)\n"
            "    caught(panics.complain, 1)\n"
            "    kit.kit_counter_push(counter, 6)\n"
            "    assert kit.kit_counter_sum(counter) == 11\n",
            kit.module_file,
        )

    def test_many_threads_at_once(self):
        self.assertRuns(
            "gate = threading.Barrier(12)\n"
            "got = []\n"
            "def run(number):\n"
            "    meter = panics.meter_new(1000)\n"
            "    gate.wait()\n"
            "    try:\n"
            "        for step in range(300):\n"
            "            panics.meter_step(meter)\n"
            "            panics.allocate(5000, step != 200 or number % 3 > 0)\n"
            "    except RattlePanic as error:\n"
            "        got.append(error.refused)\n"
            "threads = [threading.Thread(target=run, args=(n,)) for n in range(12)]\n"
            "[t.start() for t in threads]; [t.join(30) for t in threads]\n"
            "assert not any(t.is_alive() for t in threads)\n"
            "assert 1 <= got.count(False) <= 4, got\n"
        )

    def test_a_fork_after_a_panic(self):
        self.assertRuns(
            "import os\n"
            "from rattle_native import RattleError\n"
            "meter = panics.meter_new(1)\n"
            "caught(panics.complain, 1)\n"
            "child = os.fork()\n"
            "if child == 0:\n"
            "    try:\n"
            "        panics.divide(1, 1)\n"
            "    except RattleError:\n"
            "        meter.close()\n"
            "        os._exit(7)\n"
            "assert os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) == 7\n"
        )

    CALLBACK = (
        "import ctypes\n"
        "@ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.c_uint32)\n"
        "def back(number):\n"
        "    return {}\n"
        "address = ctypes.cast(back, ctypes.c_void_p).value\n"
    )

    def test_a_callback_that_returns(self):
        self.assertRuns(
            self.CALLBACK.format("number")
            + "assert panics.relay(address, 4) == 4\n"
            + "assert 'the callback gave 0' in str(caught(panics.relay, address, 0))\n"
        )

    def assertEnds(self, code, *signals):
        done = self.run_code(support.QUIET + code + "print('went on')\n")
        self.assertIn(done.returncode, signals, done.stderr)
        self.assertEqual(done.stdout, "")

    def test_a_panic_in_a_nested_call_ends_the_process(self):
        code = self.CALLBACK.format("panics.complain(number)")
        for relay in ("relay", "relay_elsewhere"):
            with self.subTest(relay):
                self.assertEnds(code + f"caught(panics.{relay}, address, 3)\n", signal.SIGILL)

    def test_a_panic_on_a_thread_of_the_library_ends_the_process(self):
        self.assertEnds("caught(panics.panic_elsewhere)\n", signal.SIGILL)

    def test_a_stack_overflow_ends_the_process(self):
        # Rattle's check of the stack traps before the guard page is reached.
        self.assertEnds("caught(panics.dig, 2**40)\n", signal.SIGTRAP)

    def test_without_the_stubs(self):
        plain = rattle_native.build(support.PANICS, catch_panics=False)
        code = (
            CODE + support.QUIET + "assert panics.divide(6, 2) == 3\ncaught(panics.divide, 1, 0)\n"
        )
        done = support.python(code, plain.module_file)
        self.assertEqual(done.returncode, signal.SIGILL, done.stderr)

    @support.crashes
    def test_a_panic_that_is_not_caught_ends_in_a_signal(self):
        done = self.run_code("panics.panic_elsewhere()\n")
        self.assertEqual(done.returncode, -signal.SIGILL)


if __name__ == "__main__":
    unittest.main()
