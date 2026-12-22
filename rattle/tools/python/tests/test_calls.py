# SPDX-License-Identifier: Apache-2.0
"""Values across the boundary, on the kit fixture and the types crate."""

import array
import copy
import ctypes
import gc
import inspect
import math
import os
import struct
import threading
import unittest

import support

from rattle_native import _runtime, _types

try:
    import numpy
except ImportError:
    numpy = None

CODES = {"u8": "B", "u16": "H", "u32": "I", "u64": "Q", "usize": "L"}
CODES.update({"i8": "b", "i16": "h", "i32": "i", "i64": "q", "isize": "l"})


def limits(name):
    size, signed = _types.INTEGERS[name]
    bits = size * 8
    return (-(2 ** (bits - 1)), 2 ** (bits - 1) - 1) if signed else (0, 2**bits - 1)


class Calls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import rattle_native

        cls.kit = rattle_native.build(support.KIT).load()
        cls.types = rattle_native.build(support.TYPES).load()
        if os.environ.get("RATTLE_NATIVE_TEST_COPIES") == "1":
            settings = rattle_native.Isolation(copies=2, checksums=True, repeatable=True)
            cls.types = rattle_native.isolated(rattle_native.build(support.TYPES), settings)

    # ------------------------------------------------------------------------------ scalars

    def test_integers_at_their_limits(self):
        for name in _types.INTEGERS:
            echo = getattr(self.types, "echo_" + name)
            low, high = limits(name)
            with self.subTest(name):
                for value in (low, low + 1, 0, 1, high - 1, high):
                    self.assertEqual(echo(value), value)
                for value in (low - 1, high + 1, 2**64 + 1, -(2**70)):
                    with self.assertRaises(OverflowError):
                        echo(value)
                for value in (1.0, "1", None, b"1", [1]):
                    with self.assertRaises(TypeError):
                        echo(value)

    def test_bool(self):
        self.assertIs(self.types.echo_bool(True), True)
        self.assertIs(self.kit.kit_not(True), False)
        for value in (1, 0, None, "x"):
            with self.assertRaises(TypeError):
                self.types.echo_bool(value)

    def test_char(self):
        for value in ("\0", "a", "é", "\ud7ff", "\ue000", "\U0010ffff"):
            self.assertEqual(self.types.echo_char(value), value)
            self.assertEqual(self.kit.kit_char_code(value), ord(value))
        for value in ("", "ab", 97, b"a"):
            with self.assertRaises(TypeError):
                self.types.echo_char(value)
        for value in ("\ud800", "\udfff"):
            with self.assertRaises(ValueError):
                self.types.echo_char(value)

    def test_floats(self):
        largest = struct.unpack("f", b"\xff\xff\x7f\x7f")[0]
        for value in (0.0, -0.0, 1.5, 5e-324, 1.7976931348623157e308, math.inf, -math.inf, 3):
            self.assertEqual(self.types.echo_f64(value), value)
        for value in (0.5, largest, -largest, math.inf):
            self.assertEqual(self.types.echo_f32(value), value)
        self.assertEqual(math.copysign(1, self.types.echo_f64(-0.0)), -1)
        self.assertTrue(math.isnan(self.types.echo_f64(math.nan)))
        self.assertTrue(math.isnan(self.types.echo_f32(math.nan)))
        with self.assertRaises(OverflowError):
            self.types.echo_f32(1e39)
        with self.assertRaises(OverflowError):
            self.types.echo_f64(10**400)
        for value in ("1", None, 1j):
            with self.assertRaises(TypeError):
                self.types.echo_f64(value)

    def test_many_arguments(self):
        values = (255, -128, 65535, -32768, 254, -127, 65534, -32767, 253, -126, 65533, -(2**31))
        expected = sum(value * weight for weight, value in enumerate(values, 1))
        self.assertEqual(self.types.many(*values), expected)

    def test_binding_of_arguments(self):
        self.assertEqual(self.kit.kit_scalars(e=3, a=1, b=-2, c=True, d=0.5), 2.5)
        self.assertEqual(self.types.copy(b"ab", lambda_=bytearray(2)), 2)
        for args, kwargs in (((), {}), ((1, 2), {}), ((1,), {"value": 2}), ((), {"other": 1})):
            with self.assertRaises(TypeError):
                self.types.echo_u8(*args, **kwargs)
        self.assertEqual(str(inspect.signature(self.kit.kit_count)), "(bytes, what)")
        self.assertIn("Not proved", self.kit.kit_count.__doc__)
        with self.assertRaisesRegex(OverflowError, r"kit_count\(\), argument 'what': 256 is out"):
            self.kit.kit_count(b"", 256)

    def test_constants_and_names(self):
        self.assertEqual((self.types.LIMIT, self.types.NEWLINE), (255, 10))
        self.assertEqual(self.types.renamed(), 7)
        self.assertEqual(self.types.__rattle__["proved"], False)

    # ------------------------------------------------------------------------------- slices

    def test_slices_of_integers(self):
        for name, code in CODES.items():
            low, high = limits(name)
            data = array.array(code, [low, high, 1])
            wide = 1 << 64
            with self.subTest(name):
                total = getattr(self.types, "sum_" + name)(data)
                self.assertEqual(total % wide, (low + high + 1) % wide)
                self.assertIsNone(getattr(self.types, "fill_" + name)(data, high))
                self.assertEqual(list(data), [high] * 3)
                getattr(self.types, "fill_" + name)(data, low)
                self.assertEqual(list(data), [low] * 3)

    def test_kinds_of_buffer(self):
        for value in (
            b"a-a",
            bytearray(b"a-a"),
            memoryview(b"-a-a-")[1:4],
            array.array("B", b"a-a"),
        ):
            self.assertEqual(self.kit.kit_count(value, 97), 2)
        raw = (ctypes.c_uint8 * 3).from_buffer_copy(b"a-a")
        self.assertEqual(self.kit.kit_count(raw, 97), 2)
        target = bytearray(b"12345")
        self.assertEqual(self.kit.kit_fill(memoryview(target)[1:4], 0), 3)
        self.assertEqual(target, b"1\0\0\x005")
        target.append(1)  # nothing holds the buffer after the call

    def test_empty_slices(self):
        self.assertEqual(self.kit.kit_count(b"", 0), 0)
        self.assertEqual(self.kit.kit_fill(bytearray(), 0), 0)
        self.assertEqual(self.types.char_sum(""), 0)
        self.assertEqual(self.types.total([]), 0)
        if (
            os.environ.get("RATTLE_NATIVE_TEST_COPIES") != "1"
        ):  # an address differs between processes
            address = self.types.slice_address(array.array("Q"))
            self.assertTrue(address and address % 8 == 0)

    def test_refused_buffers(self):
        fill, count = self.kit.kit_fill, self.kit.kit_count
        with self.assertRaisesRegex(BufferError, "read-only"):
            fill(b"abc", 0)
        with self.assertRaisesRegex(BufferError, "read-only"):
            fill(memoryview(bytearray(3)).toreadonly(), 0)
        with self.assertRaisesRegex(BufferError, "contiguous"):
            count(memoryview(b"abcdef")[::2], 0)
        with self.assertRaisesRegex(BufferError, "one dimension"):
            count(memoryview(b"abcd").cast("B", (2, 2)), 0)
        with self.assertRaisesRegex(BufferError, "aligned"):
            self.types.sum_u32(memoryview(bytearray(9))[1:].cast("I"))
        for value in (array.array("b", [1]), array.array("H", [1]), "text", [1, 2], None, 5):
            with self.assertRaises(TypeError):
                count(value, 0)
        for wrong in (array.array("i", [1]), array.array("f", [1]), b"1234"):
            with self.assertRaises(TypeError):
                self.types.sum_u32(wrong)
        released = memoryview(b"abc")
        released.release()
        with self.assertRaises(ValueError):
            count(released, 0)

    def test_buffer_is_released_after_an_error(self):
        data = bytearray(b"abc")
        with self.assertRaises(OverflowError):
            self.kit.kit_fill(data, 256)
        data.append(1)

    def test_overlap(self):
        data = bytearray(b"abcdef")
        view = memoryview(data)
        with self.assertRaisesRegex(ValueError, "shares memory"):
            self.types.copy(view[:4], view[3:])
        self.assertEqual(self.types.copy(view[:3], view[3:]), 3)
        self.assertEqual(data, b"abcabc")
        point = self.types.Point(1, 2)
        with self.assertRaisesRegex(ValueError, "shares memory"):
            self.types.swap(point, point)

    def test_floats_bools_and_chars(self):
        data = array.array("f", [1.5, -2])
        self.types.double_f32(data)
        self.assertEqual(list(data), [3, -4])
        data = array.array("d", [0.1])
        self.types.double_f64(data)
        self.assertEqual(list(data), [0.2])
        flags = bytearray([1, 0])
        self.types.flip(memoryview(flags).cast("?"))
        self.assertEqual(flags, bytes([0, 1]))
        with self.assertRaisesRegex(ValueError, "neither 0 nor 1"):
            self.types.flip(memoryview(bytearray([2])).cast("?"))
        self.assertEqual(self.types.char_sum("aé\U0010ffff"), 97 + 233 + 0x10FFFF)
        with self.assertRaises(ValueError):
            self.types.char_sum("a\udc80")
        with self.assertRaises(TypeError):
            self.types.char_sum(b"a")

    @unittest.skipUnless(numpy, "numpy is not installed")
    def test_numpy(self):
        for name in _types.INTEGERS:
            kind = {"usize": "u8", "isize": "i8"}.get(name)
            kind = kind or name[0] + str(int(name[1:]) // 8)
            data = numpy.arange(5, dtype=kind)
            self.assertEqual(getattr(self.types, "sum_" + name)(data), 10)
        flags = numpy.array([True, False])
        self.types.flip(flags)
        self.assertEqual(flags.tolist(), [False, True])
        self.assertIs(self.types.echo_bool(numpy.bool_(True)), True)
        self.assertEqual(self.types.echo_u8(numpy.uint8(255)), 255)
        grid = numpy.zeros((2, 3), dtype="u1")
        with self.assertRaises(BufferError):
            self.kit.kit_count(grid, 0)
        with self.assertRaises(BufferError):
            self.kit.kit_count(grid[:, 0], 0)
        self.assertEqual(self.kit.kit_fill(grid[1], 9), 3)
        self.assertEqual(grid.tolist(), [[0, 0, 0], [9, 9, 9]])
        with self.assertRaises(TypeError):
            self.types.sum_u32(numpy.zeros(2, dtype=">u4"))
        locked = numpy.zeros(2, dtype="u1")
        locked.flags.writeable = False
        with self.assertRaises((BufferError, ValueError)):
            self.kit.kit_fill(locked, 1)

    # ------------------------------------------------------------------ structs and pointers

    def test_structs_by_value(self):
        kit, types = self.kit, self.types
        self.assertEqual(kit.kit_pair(2**32 - 1), kit.Pair(2**32 - 1, (2**32 - 1) * 1000))
        self.assertEqual(kit.kit_swap(kit.Pair(a=1, b=2)), kit.Pair(2, 1))
        self.assertEqual(types.mirror(types.Point(1.5, 2.5)), types.Point(2.5, 1.5))
        self.assertEqual(types.rotate(types.Color(1, 2, 3)), types.Color(2, 3, 1))
        value = types.Mixed(True, "é", -128, 2**64 - 1, types.Point(1, 2))
        back = types.mix(value)
        self.assertEqual(back, types.Mixed(False, "é", -128, 2**64 - 1, types.Point(2, 1)))
        self.assertEqual(repr(back.point), "Point(x=2.0, y=1.0)")
        with self.assertRaises(TypeError):
            kit.kit_swap((1, 2))
        with self.assertRaises(TypeError):
            types.mirror(types.Color())

    def test_struct_fields_are_checked(self):
        pair = self.kit.Pair()
        self.assertEqual((pair.a, pair.b), (0, 0))
        with self.assertRaisesRegex(OverflowError, "Pair.a"):
            pair.a = 2**32
        with self.assertRaises(OverflowError):
            self.kit.Pair(b=-1)
        with self.assertRaises(AttributeError):
            pair.c = 1
        for args, kwargs in (((1, 2, 3), {}), ((1,), {"a": 1}), ((), {"c": 1}), (("1",), {})):
            with self.assertRaises(TypeError):
                self.kit.Pair(*args, **kwargs)
        with self.assertRaises(ValueError):
            self.types.Mixed(letter="\ud800")

    def test_slices_of_structs(self):
        Point = self.types.Point
        points = (Point * 2)(Point(1, 2), Point(3, 4))
        self.types.shift(points, 10)
        self.assertEqual([p.x for p in points], [11, 13])
        self.assertEqual(self.types.total(points), 30)
        self.assertEqual(self.types.total([Point(1, 2)]), 3)
        for value in ([Point(), 1], (self.types.Color * 2)(), b"x" * 16):
            with self.assertRaises(TypeError):
                self.types.total(value)
        with self.assertRaises(TypeError):
            self.types.shift([Point()], 1)

    def test_out_parameters(self):
        pair = self.kit.Pair()
        self.assertIs(self.kit.kit_out(9, pair), True)
        self.assertEqual(pair, self.kit.Pair(10, 7))
        quotient = ctypes.c_uint32(5)
        self.assertIs(self.types.divide(1, 0, quotient), False)
        self.assertEqual(quotient.value, 5)
        self.assertIs(self.types.divide(9, 2, quotient), True)
        self.assertEqual(quotient.value, 4)
        letter, flag = ctypes.c_uint32(97), ctypes.c_bool(False)
        self.types.replace(letter, flag)
        self.assertEqual((chr(letter.value), flag.value), ("z", True))
        with self.assertRaises(ValueError):
            self.types.replace(ctypes.c_uint32(0xD800), flag)
        for wrong in (5, ctypes.c_uint8(5), None):
            with self.assertRaises(TypeError):
                self.types.divide(1, 1, wrong)

    def test_options(self):
        self.assertEqual(self.kit.kit_maybe(None), 0)
        self.assertEqual(self.kit.kit_maybe(41), 42)
        with self.assertRaises(OverflowError):
            self.kit.kit_maybe(-1)
        self.assertEqual(self.types.x_or(None, 4), 4)
        self.assertEqual(self.types.x_or(self.types.Point(1, 2), 4), 1)

    @support.in_process
    def test_raw_pointers(self):
        cell = ctypes.c_uint8(77)
        self.assertEqual(self.types.peek(ctypes.addressof(cell)), 77)
        self.assertIsNone(self.types.same(None))
        self.assertEqual(self.types.same(2**64 - 1), 2**64 - 1)
        self.assertEqual(self.types.view_len(self.types.View(None, 3)), 3)
        for wrong in ("x", 1.5, b"x"):
            with self.assertRaises(TypeError):
                self.types.same(wrong)
        with self.assertRaises(OverflowError):
            self.types.same(-1)

    # ------------------------------------------------------------------------------ handles

    def count_frees(self, cls):
        """Replace the class's free function by one that also notes the address."""
        real, freed = cls._free, []

        def free(address):
            freed.append(address)
            real(address)

        cls._free = staticmethod(free)
        self.addCleanup(setattr, cls, "_free", staticmethod(real))
        return freed

    @support.in_process
    def test_handle_is_freed_once(self):
        kit, freed = self.kit, self.count_frees(self.kit.Counter)
        with kit.kit_counter_new() as counter:
            self.assertEqual(kit.kit_counter_push(counter, 2**64 - 1), 1)
            self.assertEqual(kit.kit_counter_push(counter, 3), 2)
            self.assertEqual(kit.kit_counter_sum(counter), 2)
            address = counter.address
        self.assertEqual(freed, [address])
        counter.close()
        del counter
        gc.collect()
        self.assertEqual(freed, [address])

        counter = kit.kit_counter_new()
        kit.kit_counter_free(counter)
        self.assertTrue(counter.closed)
        with self.assertRaisesRegex(ValueError, "closed"):
            kit.kit_counter_free(counter)
        with self.assertRaisesRegex(ValueError, "closed"):
            kit.kit_counter_sum(counter)
        with self.assertRaises(ValueError):
            counter.address
        self.assertEqual(len(freed), 2)

        counter = kit.kit_counter_new()
        del counter
        gc.collect()
        self.assertEqual(len(freed), 3)

    @support.in_process
    def test_handle_release(self):
        freed = self.count_frees(self.kit.Counter)
        counter = self.kit.kit_counter_new()
        address = counter.release()
        self.assertTrue(counter.closed)
        del counter
        gc.collect()
        self.assertEqual(freed, [])
        self.kit.Counter._adopt(_runtime._natives[self.path()], address).close()
        self.assertEqual(freed, [address])

    def path(self):
        return next(p for p in _runtime._natives if p.endswith("libkit.dylib"))

    @support.in_process
    def test_handle_owner_is_unique(self):
        with self.kit.kit_counter_new() as counter:
            with self.assertRaisesRegex(RuntimeError, "already owns"):
                self.kit.Counter._adopt(_runtime._natives[self.path()], counter.address)

    @support.in_process
    def test_handle_misuse(self):
        kit = self.kit
        with self.assertRaises(TypeError):
            kit.Counter()
        with kit.kit_counter_new() as counter, kit.kit_bytes_new(300, 1) as data:
            for wrong in (data, counter.address, None):
                with self.assertRaises(TypeError):
                    kit.kit_counter_sum(wrong)
                with self.assertRaises(TypeError):
                    kit.kit_counter_free(wrong)
            with self.assertRaises(TypeError):
                copy.copy(counter)
            with self.assertRaises(TypeError):
                self.types.same(counter)
            out = bytearray(kit.kit_bytes_len(data))
            self.assertEqual(kit.kit_bytes_copy(data, out), 300)
            self.assertEqual(out, bytes((1 + i) % 256 for i in range(300)))

    # ------------------------------------------------------------------------------ threads

    def together(self, count, work):
        start, errors = threading.Barrier(count), []

        def run(index):
            try:
                start.wait()
                work(index)
            except BaseException as error:
                errors.append(error)

        threads = [threading.Thread(target=run, args=(i,)) for i in range(count)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])

    def test_threads_share_a_handle(self):
        with self.kit.kit_counter_new() as counter:

            def push(index):
                for value in range(500):
                    self.kit.kit_counter_push(counter, value)

            self.together(8, push)
            self.assertEqual(self.kit.kit_counter_sum(counter), 8 * sum(range(500)))
            self.assertEqual(self.kit.kit_counter_push(counter, 0), 4001)

    def test_threads_close_a_handle(self):
        freed = self.count_frees(self.kit.Counter)
        for _ in range(50):
            counter = self.kit.kit_counter_new()

            def close(index, counter=counter):
                try:
                    self.kit.kit_counter_sum(counter)
                except ValueError:
                    pass
                counter.close()

            self.together(4, close)
        self.assertEqual(len(freed), 50)

    def test_threads_in_the_library(self):
        def work(index):
            for _ in range(20):
                self.assertEqual(self.kit.kit_spawn_sum(100), 4950)
                self.assertEqual(self.types.echo_i64(-index), -index)

        self.together(6, work)

    def test_small_python_stack(self):
        old = threading.stack_size(64 * 1024)
        self.addCleanup(threading.stack_size, old)
        self.together(1, lambda _: self.assertGreater(self.kit.kit_depth(10000), 0))


if __name__ == "__main__":
    unittest.main()
