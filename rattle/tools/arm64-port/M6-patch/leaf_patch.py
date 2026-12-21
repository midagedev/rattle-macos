# SPDX-License-Identifier: Apache-2.0
"""Recompile isolated, closed integer leaves and compare a full MIR image."""
from pathlib import Path
import os
import re
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent/"M7-mir-step"))
from boundary import read_crate, checksum, item_id

SOURCE = (here.parent/"M6-o3/source.rt").read_bytes()
# Restrict edits to audited, non-calling leaves. The rest of this fixture
# contains no macros, imports, or callers of these two leaves.
LEAF = re.compile(rb"pub fn (combine|and64)\(x: u64, y: u64\) -> u64 \{ ([xy ()&|^]+) \}")


def compile_mir(folder, text):
    src = folder/"source.rt"
    src.write_bytes(text)
    output = folder/"source.mir"
    subprocess.run([os.environ["RATTLE_BIN"], "mir", "--threads", "1",
                    "--target", "aarch64-macos", "--crate-name", "source",
                    "--output", output, src], check=True)
    return output.read_bytes()


def items(data, header):
    if data[:58] != header:
        raise ValueError("changed compiler, version or limits")
    return read_crate(data, header[7:23], header[46:50])


def splice(original, updates):
    old = items(original, original[:58])
    if not updates.keys() <= old.keys():
        raise ValueError("unknown item")
    if len(old) >= 255:
        raise ValueError("fixture needs short counts")
    data = bytearray([len(old)])
    for key, (kind, name, body) in old.items():
        if kind != "function" or len(name) >= 255:
            raise ValueError("unexpected item")
        if key in updates:
            k, label, body = updates[key]
            if k != kind or label != name:
                raise ValueError("wrong identity")
        data.extend(key + bytes([len(name)]) + name + struct.pack("<I", len(body)) + body)
    data.extend(bytes(2))  # no declarations or foreign names
    return original[:58] + data + checksum(bytes(data))


def patch(folder, old, new, original):
    before, after = old.splitlines(keepends=True), new.splitlines(keepends=True)
    if len(before) != len(after):
        raise ValueError("changed file layout")
    changed = {}
    for first, second in zip(before, after):
        if first == second:
            continue
        a, b = (LEAF.fullmatch(row.rstrip(b"\n")) for row in (first, second))
        if not a or not b or a[1] != b[1]:
            raise ValueError("requires full dependency analysis")
        changed[item_id(b"source::"+a[1])] = second
    if not changed:
        return original, 0
    delta = compile_mir(folder, b"".join(changed.values()))
    updates = items(delta, original[:58])
    if updates.keys() != changed.keys():
        raise ValueError("unexpected isolated items")
    return splice(original, updates), len(updates)


def run(folder):
    source = SOURCE
    image = compile_mir(folder, source)
    total = len(items(image, image[:58]))
    if splice(image, {}) != image:
        raise ValueError("noncanonical fixture")
    for first, second in [(b"x ^ y", b"(x ^ y) & x"), (b"x & y", b"y | x"),
                          (b"y | x", b"y | x"), (None, None)]:
        edited = source.replace(first, second, 1) if first else SOURCE
        candidate, count = patch(folder, source, edited, image)
        clean = compile_mir(folder, edited)
        if candidate != clean:
            raise ValueError("MIR differs from clean build")
        if (count != 0) != (edited != source):
            raise ValueError("edit was not applied")
        print(f"Clean MIR matched {len(clean)} bytes, rebuilt {count}, retained {total-count}")
        source, image = edited, candidate
    for bad in [SOURCE.replace(b"x: u64", b"x: u32", 1),
                SOURCE.replace(b"x ^ y", b"and64(x, y)", 1),
                b"#[inline(never)]\n"+SOURCE,
                SOURCE.replace(b"x ^ y", b"x + y", 1)]:
        try:
            patch(folder, SOURCE, bad, image)
        except ValueError:
            continue
        raise ValueError("unsupported edit accepted")
    print("Rejected signature, call, attribute and arithmetic edits")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
