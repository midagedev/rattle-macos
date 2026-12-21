# SPDX-License-Identifier: Apache-2.0
"""Challenge the fixture boundary including well-framed substitutions."""
import unittest

from boundary import Reader, checksum, compare, item_id, read_crate, read_verdict


def seal(payload):
    return payload + checksum(payload)


LIMITS = bytes.fromhex("80000000")
VERSION = b"0123456789abcdef"
MAIN = bytes.fromhex("19b5fe35680772b3")
NEXT = bytes.fromhex("838f52b1c7e8cab9")
APP = MAIN + b"\x09app::main" + bytes.fromhex(
    "3a00000000000006000a0b000000060005050206020004050500031f000000040000"
    "838f52b1c7e8cab900020b00000001060029000000000000000d0000")
LIB = NEXT + b"\x0bmylib::next" + bytes.fromhex(
    "3800000000000202000000060006000a0b000000060005050206020004050500"
    "031700000000010200000600000001060001000000000000000d0001")
HINTS = b"\1" + (9).to_bytes(8, "little") + seal(b"\0") + bytes(8)


def unit(record):
    return b"\1" + record + b"\0"


def crate(record):
    header = b"rattle " + VERSION + b" mir\n" + (10).to_bytes(8, "little") + seal(bytes(2))
    return header + seal(LIMITS) + seal(unit(record) + b"\0")


def verdict(app=APP, lib=LIB, entry=MAIN):
    return seal(LIMITS + entry + b"\2" + unit(app) + unit(lib) + HINTS)


class BoundaryTests(unittest.TestCase):
    def test_matching(self):
        self.assertEqual(item_id(b"app::main"), MAIN)
        self.assertEqual(item_id(b"mylib::next"), NEXT)
        combined = read_verdict(verdict())[1]
        compare(combined, {"app": read_crate(crate(APP), VERSION, LIMITS),
                           "mylib": read_crate(crate(LIB), VERSION, LIMITS)})

    def test_envelopes(self):
        full = verdict()
        for bad in (full[:-1], seal(full[:-8] + b"extra"), verdict(entry=NEXT),
                    verdict(lib=APP), verdict(lib=LIB[:-1]), seal(full[:-8].replace(HINTS, b"\0"))):
            with self.assertRaises(ValueError):
                read_verdict(bad)
        with self.assertRaises(ValueError):
            Reader(b"\xff\x01\0\0\0").count()
        for data, version, limits in [(crate(APP), b"0"*16, LIMITS),
                                      (crate(APP), VERSION, bytes(4)),
                                      (crate(APP)[:-1], VERSION, LIMITS)]:
            with self.assertRaises(ValueError):
                read_crate(data, version, limits)

    def test_substitution(self):
        replay = {"app": read_crate(crate(APP), VERSION, LIMITS),
                  "mylib": read_crate(crate(LIB), VERSION, LIMITS)}
        changed = APP.replace(NEXT, MAIN)
        forged = read_verdict(verdict(app=changed))[1]
        with self.assertRaisesRegex(ValueError, "unverified"):
            compare(forged, replay)
        # Even if both sides contain the same substituted call, the pinned
        # fixture must reject it. Both files have valid checksums.
        replay["app"] = read_crate(crate(changed), VERSION, LIMITS)
        with self.assertRaisesRegex(ValueError, "fixture"):
            compare(forged, replay)
        forged[b"extra-id"] = ("function", b"extra", b"")
        with self.assertRaisesRegex(ValueError, "verdict item absent"):
            compare(forged, replay)


if __name__ == "__main__":
    unittest.main()
