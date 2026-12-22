#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build strict 16/32/64-bit leaves, run and validate the linked instructions."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from check import HERE, check
from validate import Image, literal

IMPORTS = """
from std.Bool use true, false
from ValidateLeaf use TrapAt
from ValidateLeaf.Wide use AcceptedWide, ReturnsWide, validateWide, TrapsWide, validateTrapWide
"""


def variants():
    for bits in (16, 32, 64):
        for sub, op in enumerate(("plus", "minus")):
            for c in (1, 4095, 4096, 61440 if bits == 16 else 16773120):
                yield f"{op}{bits}_{c}", bits, bool(sub), c


def build(directory):
    directory.mkdir(exist_ok=True)
    (directory/"crates").write_text((HERE/"crates").read_text())
    lib, app = [], ["fn main() -> u8 {"]
    for i, (name, bits, sub, c) in enumerate(variants()):
        hi, sign = 2**bits - 1, 2**(bits-1)
        op = "-" if sub else "+"
        lib.append(f"pub fn {name}(x: u{bits}) -> u{bits} {{ x {op} {c} }}")
        # Include zero and maximum valid results and both signed halves.
        for x in (0, c, sign-1, sign, hi-c, hi):
            y = x-c if sub else x+c
            if 0 <= y <= hi:
                app.append(f"    if mylib::{name}({x}) != {y} {{ return {i+1}; }}")
    (directory/"lib.rt").write_text("\n".join(lib)+"\n")
    (directory/"main.rt").write_text("\n".join(app)+"\n    0\n}\n")
    output = directory/"wide"
    subprocess.run(["bash", HERE/"../../rattle-mac/build.sh", directory/"crates",
                    "--self-link", "-o", output], check=True)
    return output


def proof(name, bits, sub, c, words, trap):
    args = f"{bits} {str(sub).lower()} {c} {name}-words"
    site = " ".join(map(str, trap))
    return f"""
abbrev pub {name}-words : List ℕ
{name}-words = {literal(words)}

pub {name}-valid : AcceptedWide {args}
{name}-valid = (refl, refl, refl, refl)

pub {name}-result : ReturnsWide {args}
{name}-result = validateWide {args} {name}-valid

pub {name}-site : TrapAt {name}-words {site}
{name}-site = (refl, refl)

pub {name}-trap : TrapsWide {name}-words {site}
{name}-trap = validateTrapWide {args} {name}-valid {site} {name}-site
"""


def validate(exe, work):
    subprocess.run([exe], check=True)
    project = json.loads((HERE/"antt-project.json").read_text())
    project["name"] = "WideCertificates"
    for key, path in project["mounts"].items():
        project["mounts"][key] = str((HERE/path).resolve())
    project["mounts"]["ValidateLeaf"] = str(HERE)
    (work/"src").mkdir()
    (work/"antt-project.json").write_text(json.dumps(project))
    image = Image(exe)
    good, bad = [], {}
    for i, (name, bits, sub, c) in enumerate(variants()):
        symbol = "mylib::" + name
        address = image.address(symbol)
        words = [image.text[address+4*j] for j in range(16 if bits == 64 else 17)]
        good.append(proof(f"case{i}", bits, sub, c, words, image.trap(symbol)))
        if c == 4096:
            if bits == 16:
                # A perfectly encodable shifted literal that cannot inhabit u16.
                altered = words.copy()
                altered[-6] += (16-1)*1024
                key = f"bad-{i}-domain"
                bad[key] = (f"pub {key} : AcceptedWide 16 {str(sub).lower()} 65536 {literal(altered)}\n"
                            f"{key} = (refl, refl, refl, refl)\n")
            changes = [("op", -6, 1 << 30), ("shift", -6, 1 << 22), ("imm", -6, 1024),
                       ("dest", -6, 1), ("source", -6, 32), ("lr", -2, 1024),
                       ("width", 8, 1 << 14), ("ret", -1, 32)]
            for label, index, mask in changes:
                changed = words.copy()
                changed[index] ^= mask
                key = f"bad-{i}-{label}"
                bad[key] = (f"pub {key} : AcceptedWide {bits} {str(sub).lower()} {c} {literal(changed)}\n"
                            f"{key} = (refl, refl, refl, refl)\n")
            for label, width, value in [("bits", 24, c), ("literal", bits, 4097),
                                        ("wide", bits, 16777216)]:
                key = f"bad-{i}-{label}"
                bad[key] = (f"pub {key} : AcceptedWide {width} {str(sub).lower()} {value} {literal(words)}\n"
                            f"{key} = (refl, refl, refl, refl)\n")
    check(work, IMPORTS + "\n".join(good))
    check(work, IMPORTS + "\n".join(bad.values()), bad)
    print(f"{len(good)} linked leaves proved through RET and BRK, {len(bad)} mutants rejected")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--executable", type=Path, help="reuse the output of a previous run")
    inputs.add_argument("--build", type=Path, help="retain generated sources and executable in a new folder")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        if args.build:
            args.build.mkdir()
        exe = args.executable or build(args.build.resolve() if args.build else root/"build")
        validate(exe.resolve(), root)
