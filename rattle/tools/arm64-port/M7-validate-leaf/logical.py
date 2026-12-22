#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check twelve logical leaves from the proved logical_fixture.py executable."""
import argparse
import json
from pathlib import Path
import tempfile

from check import HERE, check
from logical_fixture import cases
from validate import Image, literal

IMPORTS = """
from ValidateLeaf.Logical use AcceptedLogical, ReturnsLogical, validateLogical, TrapsLogical, validateTrapLogical
"""


def proof(name, bits, op, words, trap):
    args = f"{bits} {op} {name}-words"
    site = " ".join(map(str, trap))
    return f"""
abbrev pub {name}-words : List ℕ
{name}-words = {literal(words)}

pub {name}-valid : AcceptedLogical {args}
{name}-valid = (refl, refl, refl)

pub {name}-result : ReturnsLogical {args}
{name}-result = validateLogical {args} {name}-valid

pub {name}-site : TrapAt {name}-words {site}
{name}-site = (refl, refl)

pub {name}-trap : TrapsLogical {name}-words {site}
{name}-trap = validateTrapLogical {args} {name}-valid {site} {name}-site
"""


def mutations(name, bits, op, words, trap):
    bad = {}

    def reject(label, ws, width=bits, tag=op):
        key = f"bad-{name}-{label}"
        bad[key] = (f"pub {key} : AcceptedLogical {width} {tag} {literal(ws)}\n"
                    f"{key} = (refl, refl, refl)\n")

    alu = -6 if op == 0 else -7
    for label, index, mask in [
            ("argument", 9 if bits == 64 else 10, 65536),
            ("spill", alu-3, 32768), ("left", alu-2, 32768), ("right", alu-1, 32768),
            ("opcode", alu, 1 << 30), ("shift", alu, 1024),
            ("flags", -6, 1 << 29), ("source", alu, 65536), ("dest", alu, 1),
            ("reload", -4, 32768), ("restore", -2, 32), ("return", -1, 32)]:
        changed = words.copy()
        changed[index] ^= mask
        reject(label, changed)
    if op:
        reject("missing-test", words[:-6] + words[-5:])
        reject("wrong-test", words[:-6] + [0xea11023f] + words[-5:])
    if op == 2:
        # The template defaults to OR for large tags. Reject by tag alone.
        reject("invalid", words, tag=3)
    if bits == 32:
        reject("unsupported", words, width=24)
    reject("operation", words, tag=(op+1) % 3)
    reject("width", words, width=8 if bits == 64 else 64)
    pc, target, ins = trap
    key = f"bad-{name}-trap"
    bad[key] = (f"pub {key} : TrapAt {literal(words)} {pc} {target+4} {ins}\n"
                f"{key} = (refl, refl)\n")
    return bad


def validate(root, image):
    project = json.loads((HERE/"antt-project.json").read_text())
    project["name"] = "LogicalCertificates"
    for key, path in project["mounts"].items():
        project["mounts"][key] = str((HERE/path).resolve())
    project["mounts"]["ValidateLeaf"] = str(HERE)
    (root/"src").mkdir()
    (root/"antt-project.json").write_text(json.dumps(project))
    good, bad = [], {}
    for name, bits, op in cases():
        site = image.trap(f"logical::{name}.thunk")
        count = (19 if bits == 64 else 21) + (op != 0)
        words = [image.text[site[0]+4*i] for i in range(count)]
        good.append(proof(name, bits, op, words, site))
        bad.update(mutations(name, bits, op, words, site))
    check(root, IMPORTS + "\n".join(good))
    check(root, IMPORTS + "\n".join(bad.values()), bad)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        validate(Path(tmp), Image(args.executable))
