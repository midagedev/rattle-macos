# SPDX-License-Identifier: Apache-2.0
"""Checksums and copies of a call. The faults are made on purpose, in the workers."""

import array
import math
import struct
import threading
import unittest
import warnings
from unittest import mock

import support

import rattle_native
from rattle_native import (
    Isolation,
    MismatchWarning,
    RattleCrashed,
    RattlePanic,
    ResultMismatch,
    _isolation,
)

DATA = array.array("d", [1.5, math.nan, -0.0, 0.0, math.inf, -math.nan, 5e-324] * 50)


class Copies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.types = rattle_native.build(support.TYPES)
        cls.panics = rattle_native.build(support.PANICS)
        cls.kit = rattle_native.build(support.KIT)

    def load(self, build=None, faults=(), **settings):
        self.told = []
        if settings.get("copies", 1) > 1:
            settings.setdefault("repeatable", True)
        settings.setdefault("on_mismatch", self.told.append)
        module = rattle_native.isolated(build or self.types, Isolation(**settings))
        self.addCleanup(module.__exit__)
        module._library.native.faults.update(faults)
        return module

    def processes(self, module):
        return [w and w.process.pid for w in module._library.native.workers]

    def assertTold(self, *expected):
        self.assertEqual([(m.copy, m.reason) for m in self.told], list(expected))
        self.assertEqual([m.count for m in self.told], list(range(1, len(self.told) + 1)))

    def test_no_false_alarms(self):
        plain = self.types.load()
        nan = struct.unpack("<d", struct.pack("<Q", 0xFFF8_0000_DEAD_BEEF))[0]
        for settings in ({"checksums": True}, {"copies": 2}, {"copies": 3}):
            types = self.load(**settings)
            with self.subTest(settings), warnings.catch_warnings():
                warnings.simplefilter("error")
                for value in (nan, -0.0, 0.0, math.inf, 1e-310):
                    got = struct.pack("<d", types.echo_f64(value))
                    self.assertEqual(got, struct.pack("<d", plain.echo_f64(value)))
                one, two = array.array("d", DATA), array.array("d", DATA)
                types.double_f64(one)
                plain.double_f64(two)
                self.assertEqual(one.tobytes(), two.tobytes())
                self.assertEqual(types.sum_u8(b"x" * 70000), 120 * 70000)
                self.assertEqual(types.fill_u8(bytearray(), 1), None)
                # Mixed has padding, which C may leave as it was.
                for number in range(20):
                    mixed = types.Mixed(True, "å", -3, number, types.Point(-0.0, 2.0))
                    self.assertEqual(
                        types.mix(mixed).big,
                        plain.mix(plain.Mixed(True, "å", -3, number, plain.Point(-0.0, 2.0))).big,
                    )
                points = (types.Point * 3)(*[types.Point(n, -0.0) for n in range(3)])
                types.shift(points, 0.5)
                self.assertEqual(points[2].x, 2.5)
                self.assertTold()
                self.assertEqual(rattle_native.mismatch_count(types), 0)

    def test_all_calls_with_copies(self):
        # test_calls again with each call twice, apart from those with handles or raw pointers.
        done = support.run_tests(
            "test_calls", RATTLE_NATIVE_ISOLATED="1", RATTLE_NATIVE_TEST_COPIES="1"
        )
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_checksum_finds_a_damaged_copy(self):
        for fault, reason in (("input", "input"), ("message", "result")):
            with self.subTest(fault):
                types = self.load(faults={0: fault}, checksums=True)
                data = bytearray(b"abcd")
                with self.assertRaisesRegex(ResultMismatch, "checksum") as caught:
                    types.fill_u8(data, 7) if fault == "message" else types.sum_u8(b"abc")
                self.assertEqual(caught.exception.reason, reason)
                self.assertEqual(data, b"abcd")
                self.assertTold((None, reason))
                types._library.native.faults.clear()
                self.assertEqual(types.sum_u8(b"abc"), 294)

    def test_without_checksums_the_same_faults_pass(self):
        # This shows that the faults are real, and that nothing else would find them.
        types = self.load(faults={0: "input"})
        self.assertNotEqual(types.sum_u8(b"abc"), 294)
        self.assertEqual(self.load(faults={0: "result"}).echo_u32(5), 6)

    def test_two_copies_find_a_wrong_answer(self):
        for fault, call in (
            ("result", lambda t, data: t.echo_u32(5)),
            ("buffer", lambda t, data: t.fill_u8(data, 7)),
        ):
            for index in (1, 2):
                with self.subTest(fault, index=index):
                    types = self.load(faults={index: fault}, copies=2)
                    data = bytearray(b"abcd")
                    with self.assertRaisesRegex(ResultMismatch, "different answers"):
                        call(types, data)
                    self.assertEqual(data, b"abcd")
                    self.assertTold((None, "result"))
                    self.assertEqual(self.processes(types)[1:], [None, None])
                    types._library.native.faults.clear()
                    self.assertEqual(types.echo_u32(5), 5)
        types = self.load(faults={2: "crash"}, copies=2)
        with self.assertRaises(RattleCrashed):
            types.echo_u32(5)

    def test_a_third_copy_decides(self):
        for fault, reason in (
            ("result", "result"),
            ("message", "result"),
            ("crash", "crash"),
            ("hang", "timeout"),
        ):
            for index in (1, 2):
                with self.subTest(fault, index=index):
                    types = self.load(faults={index: fault}, copies=3, timeout=3)
                    with self.assertWarnsRegex(
                        MismatchWarning, f"copy {index} was wrong"
                    ) as caught:
                        self.assertEqual(types.echo_u32(5), 5)
                    self.assertEqual(caught.filename, __file__)
                    self.assertTold((index, reason))
                    self.assertEqual(self.told[0].function, "echo_u32")
                    self.assertIsNone(self.processes(types)[index])
                    self.assertEqual(rattle_native.mismatch_count(types), 1)

    def test_a_third_copy_decides_about_buffers(self):
        for fault, index in (("buffer", 1), ("buffer", 2), ("input", 1), ("input", 2)):
            with self.subTest(fault, index=index):
                types = self.load(faults={index: fault}, copies=3)
                data = array.array("d", DATA)
                with self.assertWarns(MismatchWarning):
                    types.double_f64(data)
                expected = array.array("d", [2 * x for x in DATA])
                self.assertEqual(data.tobytes(), expected.tobytes())
                self.assertTold((index, "input" if fault == "input" else "result"))

    def test_large_buffers(self):
        # These go through shared memory. The faults hit one worker's block.
        large = array.array("d", list(DATA) * 60)
        expected = array.array("d", [2 * x for x in large]).tobytes()
        self.assertGreater(len(expected), _isolation.LARGE)
        for settings, faults, told in (
            ({}, {}, []),
            ({"checksums": True}, {}, []),
            ({"copies": 2}, {}, []),
            ({"copies": 3}, {}, []),
            ({"copies": 3}, {1: "buffer"}, [(1, "result")]),
            ({"copies": 3}, {2: "buffer"}, [(2, "result")]),
            ({"copies": 3}, {1: "input"}, [(1, "input")]),
            ({"copies": 3}, {2: "crash"}, [(2, "crash")]),
        ):
            with self.subTest(settings=settings, faults=faults), warnings.catch_warnings():
                warnings.simplefilter("ignore", MismatchWarning)
                types = self.load(faults=faults, **settings)
                for _ in range(2):
                    data = array.array("d", large)
                    types.double_f64(data)
                    self.assertEqual(data.tobytes(), expected)
                    types._library.native.faults.clear()
                self.assertTold(*told)
        for settings, faults in (
            ({"checksums": True}, {0: "input"}),
            ({"checksums": True}, {0: "late buffer"}),
            ({"copies": 2}, {2: "buffer"}),
        ):
            with self.subTest(settings=settings, faults=faults):
                types = self.load(faults=faults, **settings)
                data = array.array("d", large)
                with self.assertRaises(ResultMismatch):
                    types.double_f64(data)
                self.assertEqual(data.tobytes(), large.tobytes())

    def test_each_worker_has_its_own_block(self):
        types = self.load(copies=2)
        types.sum_u8(bytes(_isolation.LARGE))
        blocks = [w.block for w in types._library.native.workers[1:]]
        self.assertNotEqual(blocks[0].address, blocks[1].address)
        types.sum_u8(bytes(_isolation.LARGE))
        self.assertIs(types._library.native.workers[1].block, blocks[0])
        types.sum_u8(bytes(blocks[0].size + 1))
        self.assertGreater(types._library.native.workers[1].block.size, blocks[0].size)

    def test_the_third_copy_starts_only_after_a_mismatch(self):
        types = self.load(copies=3)
        types.echo_u8(1)
        first = self.processes(types)
        self.assertEqual([bool(p) for p in first], [False, True, True, False])
        types._library.native.faults[2] = "result"
        with self.assertWarns(MismatchWarning):
            types.echo_u8(1)
        types._library.native.faults.clear()
        types.echo_u8(1)
        second = self.processes(types)
        self.assertEqual(second[1], first[1])
        self.assertNotIn(second[2], (None, first[2]))

    def test_no_two_agree(self):
        for faults in (
            {1: "crash", 2: "result"},
            {1: "crash", 3: "result"},
            {2: "crash", 3: "crash"},
        ):
            with self.subTest(faults):
                types = self.load(faults=faults, copies=3)
                data = bytearray(b"ab")
                with self.assertRaisesRegex(ResultMismatch, "no two of three"):
                    types.echo_u32(3)
                self.assertEqual(data, b"ab")
                self.assertTold((None, "result"))
        types = self.load(faults={1: "crash", 2: "crash"}, copies=3)
        with self.assertRaises(RattleCrashed):
            types.echo_u32(3)

    def test_ways_to_stop(self):
        def stop(mismatch):
            raise KeyError(mismatch.function)

        fault = {1: "buffer"}
        for settings, error in (
            ({"on_mismatch": stop}, KeyError),
            ({"max_corrections": 0}, ResultMismatch),
        ):
            with self.subTest(settings):
                types = self.load(faults=fault, copies=3, **settings)
                data = bytearray(b"ab")
                with self.assertRaises(error):
                    types.fill_u8(data, 1)
                self.assertEqual(data, b"ab")
        types = self.load(faults=fault, copies=3)
        with warnings.catch_warnings():
            warnings.simplefilter("error", MismatchWarning)
            data = bytearray(b"ab")
            with self.assertRaises(MismatchWarning):
                types.fill_u8(data, 1)
            self.assertEqual(data, b"ab")

    def test_the_limit(self):
        types = self.load(faults={2: "result"}, copies=3, max_corrections=2)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.assertEqual([types.echo_u8(1), types.echo_u8(2)], [1, 2])
            with self.assertRaisesRegex(ResultMismatch, "bad memory, or a function") as caught:
                types.echo_u8(3)
        self.assertEqual(caught.exception.reason, "limit")
        self.assertEqual(rattle_native.mismatch_count(types), 3)

    def test_the_callback_may_call_the_module(self):
        types = self.load(
            faults={2: "result"},
            copies=3,
            on_mismatch=lambda m: self.told.append(m) or types.sum_u8(b"a"),
            repeatable=["echo_u8"],
        )
        with self.assertWarns(MismatchWarning):
            self.assertEqual(types.echo_u8(1), 1)
        self.assertTold((2, "result"))

    def test_an_argument_that_changes_during_the_call(self):
        def early(worker, job, fault=()):
            data[0] = 9  # after the checksum, and before the worker's copy
            return give(worker, job, fault)

        give = _isolation._Worker.give
        for when in ("early", "late"):
            with self.subTest(when):
                panics = self.load(self.panics, checksums=True)
                panics.rest(0)
                data = bytearray(b"abcd")
                if when == "late":
                    threading.Timer(0.3, data.__setitem__, (0, 9)).start()
                with mock.patch.object(
                    _isolation._Worker, "give", early if when == "early" else give
                ):
                    with self.assertRaisesRegex(ResultMismatch, "Another thread") as caught:
                        panics.rest_with(data, 1500)
                self.assertEqual(caught.exception.reason, "caller")
                self.assertTold((None, "caller"))

    def test_a_panic_in_every_copy(self):
        for copies in (2, 3):
            panics = self.load(self.panics, copies=copies, repeatable=["divide"])
            with self.subTest(copies):
                with self.assertRaisesRegex(RattlePanic, "divide by zero"):
                    panics.divide(1, 0)
                self.assertTold()
                self.assertEqual(panics.divide(8, 4), 2)

    def test_only_named_functions_are_repeated(self):
        kit = self.load(self.kit, copies=2, repeatable=["kit_pair"])
        with kit.kit_counter_new() as counter:
            kit.kit_counter_push(counter, 3)
            self.assertEqual(self.processes(kit)[1:], [None, None])
            self.assertEqual(kit.kit_pair(2).b, 2000)
            self.assertTrue(all(self.processes(kit)))
            self.assertEqual(kit.kit_counter_sum(counter), 3)

    def test_settings_that_are_refused(self):
        for error, words in (
            (ValueError, {"copies": 4}),
            (ValueError, {"copies": 0}),
            (ValueError, {"copies": 2}),
            (TypeError, {"copies": 2, "repeatable": "echo_u8"}),
            (ValueError, {"copies": 2, "repeatable": True, "max_corrections": 1}),
        ):
            with self.subTest(words), self.assertRaises(error):
                Isolation(**words)
        self.assertTrue(Isolation(copies=3, repeatable=True).checksums)
        for name, words in (
            ("kit_counter_push", "a handle of its own"),
            ("nothing", "no function"),
        ):
            with self.subTest(name), self.assertRaisesRegex(ValueError, words):
                rattle_native.isolated(self.kit, Isolation(copies=2, repeatable=[name]))
        kit = self.load(self.kit, copies=2)
        with self.assertRaisesRegex(NotImplementedError, "a handle of its own"):
            kit.kit_counter_new()


if __name__ == "__main__":
    unittest.main()
