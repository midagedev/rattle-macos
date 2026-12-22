#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Prove translation of real strict u8 additions and subtractions. See README for build commands."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from validate import certificate, linked_words, literal

HERE = Path(__file__).resolve().parent
IMPORTS = """
from Prim.Native.Nat use ℕ
from std.List use List, [], ◌∷◌
from std.Path use refl
from ValidateLeaf use Accepted, Returns, validate, AcceptedSub, ReturnsSub, validateSub
"""


def check(directory, source, rejected=()):
    (directory/"src/Lib.antt").write_text(IMPORTS + source)
    run = subprocess.run([os.environ.get("ANTT", "antt"), "check", "-j", "1",
                          "--no-cache", "--no-advice", "src/Lib.antt"],
                         cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True)
    names = set(re.findall(r"in `(bad-[a-zA-Z0-9_-]+)`", run.stdout))
    if (run.returncode != int(bool(rejected)) or names != set(rejected)
            or f"{len(rejected)} rejected, 0 with holes" not in run.stdout):
        raise RuntimeError(run.stdout)
    print(run.stdout.splitlines()[-1].split(";")[0])


def negatives(words, subtract=False):
    bad = {}

    def reject(label, c, ws):
        name = ("bad-sub-" if subtract else "bad-") + label
        predicate = "AcceptedSub" if subtract else "Accepted"
        bad[name] = f"pub {name} : {predicate} {c} {literal(ws)}\n{name} = (refl, refl)\n"

    for label, index, mask in [
            ("opcode", 11, 1 << 30), ("flags", 11, 1 << 29),
            ("immediate", 11, 1024), ("shift", 11, 1 << 22),
            ("source", 11, 32), ("destination", 11, 1),
            ("trap-op", 5, 1 << 31), ("guard", 4, 1),
            ("stack", 2, 1 << 14), ("reload", 13, 1 << 15),
            ("restore", 15, 1 << 10), ("return", 16, 32)]:
        copy = words.copy()
        copy[index] ^= mask
        reject(label, 7, copy)
    reject("truncated", 7, words[:-1])
    reject("trailing", 7, words + [0xd503201f])
    reject("mir", 6, words)
    # Otherwise identical template with an out-of-domain MIR literal.
    copy = words.copy()
    copy[11] += (256 - 7)*1024
    reject("width", 256, copy)
    return bad


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path, help="linked fixture from this directory")
    parser.add_argument("--proved", type=Path, help="optional retained M7-path p executable")
    args = parser.parse_args()
    subprocess.run([args.executable.resolve()], check=True)
    values = {"one": 1, "seven": 7, "large": 130, "edge": 255}
    sub = {"down": 1, "less": 7, "minus": 130, "bottom": 255}
    values.update(sub)
    leaves = {name: linked_words(args.executable, f"mylib::{name}") for name in values}
    if args.proved:
        leaves["proved"] = linked_words(args.proved, "mylib::next.thunk")
        values["proved"] = 1
    good = [certificate(name, words, values[name], subtract=name in sub) for name, words in leaves.items()]
    bad = negatives(leaves["seven"])
    bad.update(negatives(leaves["less"], subtract=True))
    project = json.loads((HERE/"antt-project.json").read_text())
    project["name"] = "LeafCertificates"
    for key, path in project["mounts"].items():
        project["mounts"][key] = str((HERE/path).resolve())
    project["mounts"]["ValidateLeaf"] = str(HERE)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"src").mkdir()
        (root/"antt-project.json").write_text(json.dumps(project))
        check(root, "\n".join(good))
        check(root, "\n".join(bad.values()), bad)
    print(f"proved {len(good)} linked leaves and rejected {len(bad)} mutants")


if __name__ == "__main__":
    main()
