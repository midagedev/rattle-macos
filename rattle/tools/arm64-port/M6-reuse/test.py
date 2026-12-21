# SPDX-License-Identifier: Apache-2.0
import unittest
from check import Index, canonical, regions
from mir import Packed, encode


def ty(name):
    return ("Ty", "Int", ("IntTy", name))


def local(i):
    return ("Local", i)


def copy(i):
    return ("Operand", "Copy", local(i))


def tree(a, b, value=42, t="U32", op="Sub"):
    return ("Binary", ty(t), ("BinaryOp", op, ("Mode", "Strict")),
            ("Input", a, ty(t)), ("Input", b, ty(t)), ("Operand", "Constant", ty(t), ("u64", value)))


def assign(out, a, b):
    return ("Statement", "Assign", local(out),
            ("Rvalue", "Binary", ("BinaryOp", "BitAnd"), ty("U32"), copy(a), copy(b)))


def function(*statements):
    return ("Function", "Function", ("Generics", "Generics", ("u32", 0), ("*Term",)),
            ("*Ty", ty("U32"), ty("U32")), ty("U32"), ("*Ty", ty("U32"), ty("U32")),
            ("Entry", "Start"), ("Body", *statements))


class Tests(unittest.TestCase):
    def test_shape(self):
        a = tree(0, 1)
        self.assertEqual(canonical(a, "exact"), canonical(tree(11, 9), "exact"))
        for other, mode in [(tree(0, 1, 24), "constants"), (tree(0, 1, t="U64"), "integers")]:
            self.assertNotEqual(canonical(a, "exact"), canonical(other, "exact"))
            self.assertEqual(canonical(a, mode), canonical(other, mode))
        self.assertNotEqual(canonical(a, "all"), canonical(tree(2, 2), "all"))
        self.assertNotEqual(canonical(a, "all"), canonical(tree(0, 1, op="Add"), "all"))

    def test_call_identity(self):
        a = ("FunctionRef", "Function", ("ItemId", 1), ("*GenericArg",))
        b = ("FunctionRef", "Function", ("ItemId", 2), ("*GenericArg",))
        self.assertEqual(canonical(a, "callees"), canonical(b, "callees"))
        self.assertNotEqual(canonical(a, "constants"), canonical(b, "constants"))
        self.assertNotEqual(canonical(("pair", a, a), "all"), canonical(("pair", a, b), "all"))

    def test_collision(self):
        index = Index(lambda _: b"forced")
        index.add(b"a", 1)
        index.add(b"b", 2)
        index.add(b"a", 1)
        self.assertEqual(index.stats()["shared_groups"], 0)
        index.add(b"a", 3)
        self.assertEqual(index.stats(), dict(total=4, distinct=2, shared_groups=1,
                                           shared_occurrences=3, owner_reuses=1, collisions=1))

    def test_region_boundaries(self):
        a, b = assign(2, 0, 1), assign(3, 2, 1)
        self.assertEqual(len(list(regions(function(a, b)))), 1)
        self.assertFalse(list(regions(function(a, ("Statement", "Label", ("u32", 0)), b))))
        self.assertFalse(list(regions(function(a, ("Statement", "Loop", ("Body", b))))))
        self.assertEqual(len(list(regions(function(("Statement", "Loop", ("Body", a, b)))))), 1)

    def test_roundtrip(self):
        sample = function(assign(2, 0, 1), ("Statement", "Return", copy(2)))
        data = encode(sample)
        reader = Packed(data)
        self.assertEqual(reader.node("Function"), sample)
        reader.finish()
        with self.assertRaises(ValueError):
            Packed(data[:-1]).node("Function")
        with self.assertRaises(ValueError):
            Packed(bytes([255, 0, 0, 0, 0])).node("Local")


if __name__ == "__main__":
    unittest.main()
