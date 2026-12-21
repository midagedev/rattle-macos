# SPDX-License-Identifier: Apache-2.0
"""Compare reuse results with fresh Apple assembler words and reject bad hits."""
import argparse
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"M7-writes"))
from measure import section


def actual(obj):
    text = section(obj.read_bytes())
    names = subprocess.check_output(["nm", "-n", obj], text=True)
    seeds = {}
    for name, tag, index, expected in [("plus", 4, 7, 0x913ffc01), ("minus", 6, 8, 0xd1400401)]:
        addr, = re.findall(rf"^([0-9a-fA-F]+) [tT] app::{name}$", names, re.M)
        offset = int(addr, 16) + 4*index
        word, = struct.unpack_from("<I", text, offset)
        if word != expected:
            raise ValueError((name, hex(word)))
        seeds[tag] = word
    return seeds


def examples(root, seeds):
    lines = [".text"]
    rows = []
    for tag in (0, 1, 2, 4, 5, 6):
        wide, sub, left = tag >> 2, tag >> 1 & 1, tag & 1
        op, r = ("sub" if sub else "add"), ("x" if wide else "w")
        seed = seeds.get(tag, 0x11001c01 | wide << 31 | sub << 30)
        for m, n, d in [(4096, 15, 2), (0, 2, 2), (0xfff000, 0, 15), (4095, 8, 7)]:
            literal = f"#{m}" if m < 4096 else f"#{m >> 12}, lsl #12"
            lines.append(f"{op} {r}{d}, {r}{n}, {literal}")
            rows.append((tag, seed, wide, sub, left, m, n, d))
    subprocess.run(["clang", "-arch", "arm64", "-x", "assembler", "-c", "-", "-o", "words.o"],
                   input="\n".join(lines)+"\n", text=True, cwd=root, check=True)
    words = section((root/"words.o").read_bytes())
    if len(words) != 4*len(rows):
        raise ValueError("unexpected assembly size")
    results = {}
    for i, (row, (w,)) in enumerate(zip(rows, struct.iter_unpack("<I", words))):
        tag, seed, _, _, _, m, n, d = row
        args = " ".join(map(str, row))
        results[f"fresh-{i}"] = (f"(hit {args} ≡ true) × (patch {seed} {m} {n} {d} ≡ ", str(w), str(w ^ 32), ")")
    return results


def guard_cases():
    # Invalid width, operation and side integers may collide with genuine
    # three-bit keys. They must fail before consuming a cached template.
    cases = {
        "wrong-width": (4, 0x91000000, 0, 0, 0, 7, 1, 2),
        "wrong-op": (4, 0x91000000, 1, 1, 0, 7, 1, 2),
        "wrong-side": (4, 0x91000000, 1, 0, 1, 7, 1, 2),
        "literal-minus-register": (7, 0xd1000000, 1, 1, 1, 7, 1, 2),
        "op-alias": (4, 0x91000000, 0, 2, 0, 7, 1, 2),
        "side-alias": (2, 0x11000000, 0, 0, 2, 7, 1, 2),
        "flags": (4, 0xb1000000, 1, 0, 0, 7, 1, 2),
        "stale-op": (4, 0xd1000000, 1, 0, 0, 7, 1, 2),
        "stale-width": (4, 0x11000000, 1, 0, 0, 7, 1, 2),
        "unaligned": (4, 0x91000000, 1, 0, 0, 4097, 1, 2),
        "too-large": (4, 0x91000000, 1, 0, 0, 1 << 24, 1, 2),
        "scratch": (4, 0x91000000, 1, 0, 0, 3, 16, 2),
        "sp": (4, 0x91000000, 1, 0, 0, 3, 1, 31),
    }
    return {name: ("hit " + " ".join(map(str, row)) + " ≡ ", "false", "true", "")
            for name, row in cases.items()}


def check(obj):
    ops = (HERE.parents[2]/"compiler/backend/codegen/optimizing/ir/mid/specs/Ops.antt").read_text()
    for name in ("Add", "Sub"):
        clause = f"bin BinOp.{name} w a b = wrapping_{name.lower()} w a b"
        if ops.splitlines().count(clause) != 1:
            raise ValueError(f"review Mid {name} semantics")
    config = json.loads((HERE/"antt-project.json").read_text())
    config["mounts"] = {k: str((HERE/v).resolve()) for k, v in config["mounts"].items()}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        cases = examples(root, actual(obj) if obj else {})
        cases.update(guard_cases())
        (root/"antt-project.json").write_text(json.dumps(config))
        (root/"src").mkdir()
        path = root/"src/Lib.antt"
        cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-cache", "--no-advice", path]
        for bad in (False, True):
            source = "from std.Bool use false\n" + (HERE/"src/Lib.antt").read_text()
            for name, (prefix, good, wrong, suffix) in cases.items():
                proof = "(refl, refl)" if suffix else "refl"
                source += f"\npub case-{name} : {prefix}{wrong if bad else good}{suffix}\ncase-{name} = {proof}\n"
            path.write_text(source)
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
            log = result.stdout + result.stderr
            if bad:
                missing = [name for name in cases if f"in `case-{name}`" not in log]
                if result.returncode != 1 or missing:
                    raise ValueError((missing, log[:800]))
            elif result.returncode or "0 with holes" not in log:
                raise ValueError(log[:800])
            else:
                print(log)
        print(f"Verified 24 fresh words and 13 misses, rejected {len(cases)} mutations")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--object", type=Path, help="retained M6-bool native.o")
    check(parser.parse_args().object)
