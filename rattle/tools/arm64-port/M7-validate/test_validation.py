# SPDX-License-Identifier: Apache-2.0
"""Exercise validation scope selection and compiled-proof checks without a native build."""
from pathlib import Path
from types import SimpleNamespace
import unittest

import native
from boundary import checksum, item_id
from check_parses import sealed_names
from entrypoint import inspect_entry


def fixture():
    layers = [("app", ["main"]), ("demo", ["small", "medium"]), ("other", ["ignored"]),
              ("demo", ["large"]), ("empty", [])]
    units = []
    indices = []
    data = bytearray(12)
    data.append(len(layers))
    for name, members in layers:
        units.append(SimpleNamespace(path=Path(f"{name}.typing")))
        data.append(len(members))
        for member in members:
            if name == "demo":
                indices.append(len(data))
            label = f"{name}::{member}".encode()
            data.extend(item_id(label))
            data.append(len(label))
            data.extend(label)
            # Counted body followed by a declaration count after the last record.
            data.extend(b"\x01\0\0\0X")
        data.append(0)
    return bytes(data) + checksum(data), units, indices


class Validation(unittest.TestCase):
    def test_compiled_seal(self):
        prefix = "Rattle-mir-specs.VTwo"
        proof = dict(kind="def", axiom=False, private=False, name="validateMemory",
                     kernel={"sealed": prefix + ".validateMemory"})
        obj = dict(kind="module", module=prefix, axioms=[], holes=[], skipped_declarations=[],
                   interface={"globals": [proof]})
        self.assertEqual(sealed_names(obj, "VTwo"), {"validateMemory"})
        for field in ("axioms", "holes", "skipped_declarations"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                sealed_names(dict(obj, **{field: ["bad"]}), "VTwo")
        with self.assertRaises(ValueError):
            sealed_names(obj, "VTyped")
        for patch in (dict(kernel={"def": prefix + ".validateMemory"}),
                      dict(kernel={"sealed": "Wrong.validateMemory"}),
                      dict(axiom=True), dict(private=True)):
            with self.subTest(patch=patch):
                wrong = dict(obj, interface={"globals": [dict(proof, **patch)]})
                self.assertEqual(sealed_names(wrong, "VTwo"), set())

    def test_dependent_targets(self):
        label, child = b"driver::main", b"mylib::next"
        main, dest = item_id(label), item_id(child)
        body = bytearray(79)
        body[29] = body[57] = 4
        body[32:40] = body[60:68] = dest
        body[49] = 40
        def read():
            items = {main: ("function", label, bytes(body)), dest: ("function", child, b"")}
            return inspect_entry(main, items, {main: (0, 0, 14, 39)}, {"driver::main.thunk": (128, 2)})
        self.assertEqual(read()["argument"], 40)
        self.assertTrue(read()["twice"])
        body[60] ^= 1
        with self.assertRaisesRegex(ValueError, "same function"):
            read()

    def test_error_on_multiline_term(self):
        source = "pub entry-value :\n    A\nentry-value =\n    bad\n\npub other : A\nother = bad\n"
        def matches(filename, line):
            message = f"error: type mismatch\n  --> {filename}:{line}:5\n"
            return native.rejected_at(message, Path("/tmp/VTyped.antt"), source, "entry-value")
        self.assertTrue(matches("/tmp/VTyped.antt", 4))
        self.assertFalse(matches("/other/VTyped.antt", 4))
        self.assertFalse(matches("VTyped.antt", 6))
        self.assertFalse(matches("VTyped.antt", 7))

    def test_all_layers_in_verdict_order(self):
        data, units, positions = fixture()
        names, scope = native.crates.select(["demo"], data, units, ["demo::large"])
        self.assertEqual(names, ["demo::large", "demo::small", "demo::medium"])
        self.assertEqual(scope, [dict(name="demo", layers=[1, 3], positions=positions)])
        self.assertEqual(list(native.parse_all.positions(data))[1:3], positions[:2])
        self.assertEqual(list(native.parse_all.declarations(data)), [])

    def test_library_refusals(self):
        data, units, _ = fixture()
        for names, phrase in ((["demo", "demo"], "repeated"), (["missing"], "missing"),
                              (["empty"], "no surviving"), (["../demo"], "invalid")):
            with self.subTest(names=names), self.assertRaisesRegex(ValueError, phrase):
                native.crates.select(names, data, units, [])
        with self.assertRaisesRegex(ValueError, "layer count"):
            native.crates.select(["demo"], data, units[:-1], [])
        with self.assertRaisesRegex(ValueError, "checksum"):
            native.crates.select(["demo"], data[:-1] + bytes([data[-1] ^ 1]), units, [])

    def test_missing_execution_proof(self):
        with self.assertRaisesRegex(ValueError, "missing evidence"):
            native.crates.render({"functions": [], "crates": [{"positions": [14]}]})

    def test_numeric_link_options_only(self):
        valid = ["--table-space", "268435456", "--stack-size", "8388608"]
        self.assertEqual(native.relink.parameters(valid), valid)
        for bad in (["--stack-size"], ["--output", "1"], ["--table-space", "١"],
                    ["--stack-size", "-2"], ["--table-space", str(2**64)]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                native.relink.parameters(bad)

    def test_proof_inventory(self):
        report = dict(functions=[{}, {}], crates=[{}])
        basic = native.artifacts.expected(report)
        self.assertEqual(basic["VCrates"], {"crate-0"})
        self.assertIn("typed-1", basic["VTyped"])
        self.assertNotIn("signed-exit", basic["VTyped"])
        launch = native.artifacts.expected(dict(report, entry={}))
        self.assertIn("signed-exit", launch["VTyped"])
        self.assertIn("through-wrapper", launch["VLib"])
        self.assertIn("trace", launch["VPreserve"])
        self.assertIn("indexed", launch["VObjectIndex"])
        self.assertIn("checked-launch", launch["VTyped"])
        self.assertNotIn("checked-helper", launch["VTyped"])
        helper = native.artifacts.expected(dict(report, entry={"darwin_stack_suffix": True}))
        self.assertIn("checked-helper", helper["VTyped"])
        self.assertIn("failure", helper["VStartupHelper"])


if __name__ == "__main__":
    unittest.main()
