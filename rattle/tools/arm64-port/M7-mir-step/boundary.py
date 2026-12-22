# SPDX-License-Identifier: Apache-2.0
"""Read the two MIR envelopes used in M7-path and compare named items."""
from hashlib import sha256
from pathlib import Path
import re
import struct

# compiler/encoding/src/checksum.rt uses four parallel lanes and a padded
# final block (even for aligned inputs). This checks integrity, not origin.
MASK = (1 << 64) - 1
SEED = 0x8F3AD52C69E41B7D


def mix(state, word):
    value = state ^ (word * 0xD6B14C937E25A8F7 & MASK)
    return ((value << 29) | (value >> 35)) * SEED & MASK


def checksum(data):
    lanes = [SEED] * 4
    for block in struct.iter_unpack("<4Q", data + bytes(32 - len(data) % 32)):
        lanes = [mix(s, w) for s, w in zip(lanes, block)]
    result = len(data)
    for lane in lanes:
        result = mix(result, lane)
    return struct.pack("<Q", result)


def checked(data):
    payload = data[:-8]
    if checksum(payload) != data[-8:]:
        raise ValueError("invalid MIR checksum")
    return payload


class Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def take(self, count):
        end = self.pos + count
        if end > len(self.data):
            raise ValueError("truncated MIR")
        result = self.data[self.pos:end]
        self.pos = end
        return result

    def number(self, size):
        return int.from_bytes(self.take(size), "little")

    def count(self):
        n = self.number(1)
        if n == 255:
            n = self.number(4)
            if n < 255:
                raise ValueError("noncanonical MIR length")
        return n

    def unit(self, items):
        # codegen::Unit contains two lists of Named<Packed...>.
        for kind in ("function", "declaration"):
            for _ in range(self.count()):
                key = self.take(8)
                name = self.take(self.count())
                body = self.take(self.number(4))
                if key in items:
                    raise ValueError("duplicate MIR item id")
                items[key] = (kind, name, body)

    def finish(self):
        if self.pos != len(self.data):
            raise ValueError("trailing MIR data")


def item_id(name):
    # compiler/base/src/item.rt ItemId::root and ItemId::child
    value = 0xCBF29CE484222325
    for byte in name.replace(b"::", b"\xff") + b"\xff":
        value = (value ^ byte) * 0x100000001B3 & MASK
    return struct.pack("<Q", value)


def read_verdict(data):
    limits, main, items = read_program(data)
    if main != item_id(b"app::main"):
        raise ValueError("wrong verdict entry point")
    return limits, items


def read_program(data):
    reader = Reader(checked(data))
    limits, main = reader.take(4), reader.take(8)
    items = {}
    for _ in range(reader.count()):
        reader.unit(items)
    # This fixture has no optimizer hints. The rope contains one run
    # encoding an empty list with its own checksum and no trailing zeros.
    if (reader.count() != 1 or reader.number(8) != 9
            or checked(reader.take(9)) != b"\0" or reader.number(8)):
        raise ValueError("unexpected verdict hints")
    reader.finish()
    return limits, main, items


def read_crate(data, version, limits):
    reader = Reader(data)
    if reader.take(28) != b"rattle " + version + b" mir\n":
        raise ValueError("wrong per-crate MIR compiler or kind")
    if reader.number(8) != 10 or checked(reader.take(10)) != bytes(2):
        raise ValueError("expected empty MIR versions")
    if checked(reader.take(12)) != limits:
        raise ValueError("inconsistent MIR limits")
    unit = Reader(checked(data[reader.pos:]))
    items = {}
    unit.unit(items)
    if unit.count():
        raise ValueError("unexpected foreign names")
    unit.finish()
    return items


def compare(items, crates, literal=41):
    all_items = {}
    for crate, unit in crates.items():
        if all_items.keys() & unit.keys():
            raise ValueError("duplicate item id across crates")
        all_items.update(unit)
        if crate in ("app", "mylib"):
            for key, value in unit.items():
                if items.get(key) != value:
                    raise ValueError("unverified application item")
    for key, value in items.items():
        if all_items.get(key) != value:
            raise ValueError("verdict item absent or changed in replay")
    for crate, name, digest in [
        ("app", b"app::main", "635eca5c805f5241b58d4f2f58e384922c73d3707c14d2a5ff08a195885f4c33"),
        ("mylib", b"mylib::next", "84e19211943ec04f40711d7dcb2014840e815aec7664c0c2f6233a32b6a0f2e5"),
    ]:
        key = item_id(name)
        if key not in crates[crate]:
            raise ValueError("missing fixture item")
        kind, label, body = items[key]
        # Pin the original body except for the one u8 argument. The replay
        # and the AnTT parser both consume the original, unmodified bytes.
        if crate == "app":
            if not 0 <= literal < 42 or body[47:48] != bytes([literal]):
                raise ValueError("unexpected caller literal")
            body = body[:47] + bytes([41]) + body[48:]
        record = label + struct.pack("<I", len(body)) + body
        if kind != "function" or name != label or sha256(record).hexdigest() != digest:
            raise ValueError("unexpected MIR fixture")
    print(f"Matched all {len(items)} verdict items against {len(all_items)} replay items")


def verify(mir, verdict, literal=41):
    limits, items = read_verdict(verdict.read_bytes())
    if limits != struct.pack("<I", 128):
        raise ValueError("unexpected fixture limits")
    crates = {}
    version = None
    for line in verdict.with_name("objects.tsv").read_text().splitlines():
        if not line.startswith("crate\t"):
            continue
        _, crate, directory = line.split("\t")
        if crate not in CRATES or crate in crates:
            raise ValueError("unexpected crate inventory")
        with (Path(directory) / (crate + ".rto")).open("rb") as obj:
            header = re.fullmatch(rb"rattle ([0-9a-f]{16}) object\n", obj.readline(64))
        if not header or version is not None and version != header[1]:
            raise ValueError("inconsistent compiler object header")
        version = header[1]
        path = mir if crate == "mylib" else mir.with_name(crate + ".mir")
        crates[crate] = read_crate(path.read_bytes(), version, limits)
    if crates.keys() != CRATES:
        raise ValueError("incomplete crate inventory")
    compare(items, crates, literal)
    return items[item_id(b'app::main')][2], items[item_id(b'mylib::next')][2]


CRATES = set("core os access global alloc heap std mylib app".split())
