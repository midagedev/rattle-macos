#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check text symbols and the overflow handler directly in signed native images."""
import argparse
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import struct
import subprocess
import tempfile

from symbols import certificate, symbols

HERE = Path(__file__).resolve().parent
SPEC = spec_from_file_location("validator", HERE.parent / "M7-validate/check.py")
validator = module_from_spec(SPEC)
SPEC.loader.exec_module(validator)
IMPORTS = """pub mod Image
pub mod Machine
pub mod Symbols
from Validate.Symbols use Named, certify, accepted, thunkName, overflowName
from std.Path use refl, ◌≡◌
from std.Bool use false
from std.List use [], ◌∷◌
"""


def check(src, declarations):
    (src / "Lib.antt").write_text(IMPORTS + declarations)
    run = subprocess.run([os.environ.get("ANTT", "antt"), "check", "-j", "1",
                          "--no-cache", "--no-advice", "src/Lib.antt"], cwd=src.parent,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if run.returncode or "0 rejected, 0 with holes" not in run.stdout:
        raise RuntimeError(run.stdout)


def negative(label, name, pc, row):
    text = validator.numbers(name.encode())
    return f"pub {label} : accepted {text} {pc} {row} ≡ false\n{label} = refl\n"


def checked_path(i, name, pc, row):
    path = "overflowName"
    if name != "_overflow":
        segments = [validator.numbers(x.encode()) for x in name.removesuffix(".thunk").split("::")]
        path = "(thunkName [ " + ", ".join(segments) + " ])"
    return (certificate(f"symbol{i}", name, pc, row) +
            f"pub path{i} : Named {path} {pc}\npath{i} = symbol{i}\n")


def mutants(binary, name, pc, index):
    # Only proposes corruption sites. AnTT independently locates the table.
    pos = 32
    for _ in range(6):
        pos += struct.unpack_from("<I", binary, pos+4)[0]
    start, n, strings, size = struct.unpack_from("<IIII", binary, pos+8)
    offset = start + 16*index
    key = struct.unpack_from("<I", binary, offset)[0]
    end = strings + key + len(name.encode())
    for label, at, fmt, patch in [
            ("missing", pos, "I", 0), ("duplicate-command", pos+24, "I", 2),
            ("overlap", pos+12, "I", n+4096), ("strsize", pos+20, "I", len(binary)-strings+1),
            ("strx", offset, "I", size), ("type", offset+4, "B", 1),
            ("section", offset+5, "B", 2), ("value", offset+8, "Q", pc+4),
            ("terminator", end, "B", 65), ("spelling", end-1, "B", 0),
            ("duplicate-name", start+16*((index+1) % n), "I", key)]:
        changed = bytearray(binary)
        struct.pack_into("<" + fmt, changed, at, patch)
        if changed == binary:
            raise ValueError(f"mutation {label} had no effect")
        yield "bad-" + label, bytes(changed)


def exercise(exe, names):
    data, binary, groups, selected = validator.inputs(exe, names)
    names = [name+".thunk" for name in names]+["_overflow"]
    linked = symbols(binary)
    with tempfile.TemporaryDirectory() as tmp:
        src = validator.stage(Path(tmp), data, binary, groups, selected)
        (src / "Symbols.antt").write_text((HERE / "Symbols.antt").read_text())
        good = [checked_path(i, name, *linked[name]) for i, name in enumerate(names)]
        check(src, "".join(good))
        print(f"{exe}: {len(good)} signed symbol certificates accepted", flush=True)
        bad = {}
        for i, name in enumerate(names):
            pc, row = linked[name]
            for what, text, value, idx in [
                    ("address", name, pc+4, row), ("row", name, pc, row+1),
                    ("prefix", name[:-1], pc, row), ("nul", name+"\0", pc, row)]:
                label = f"bad-{what}-{i}"
                bad[label] = negative(label, text, value, idx)
        check(src, "".join(bad.values()))
        # Alter the staged bytes after signature verification, so the checker
        # must reject each corrupted field without relying on codesign.
        chosen = names[0]
        pc, row = linked[chosen]
        altered = 0
        for label, changed in mutants(binary, chosen, pc, row):
            (src / "Image.antt").write_text(validator.pages_source(changed))
            check(src, negative(label, chosen, pc, row))
            altered += 1
        print(f"{len(bad)} wrong claims and {altered} altered images rejected", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("names", nargs="+", help="fully qualified function names before .thunk")
    args = parser.parse_args()
    exercise(args.executable.resolve(), args.names)
