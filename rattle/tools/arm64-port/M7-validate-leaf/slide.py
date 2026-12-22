#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Instantiate a slide certificate in a private copy of a staged M7-validate entry."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def run(work, names=()):
    checked = subprocess.run([os.environ.get("ANTT", "antt"), "check", "-j", "1",
                              "--no-advice", "--no-cache", "src/Lib.antt"], cwd=work,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    rejected = set(re.findall(r"in `(bad-slide-[a-z-]+)`", checked.stdout))
    if (rejected != set(names) or checked.returncode != int(bool(names)) or
            f"{len(names)} rejected, 0 with holes" not in checked.stdout):
        raise RuntimeError(checked.stdout)
    print(checked.stdout.splitlines()[-1].split(";")[0])


def exercise(project, work):
    shutil.copytree(project/"src", work/"src")
    shutil.copyfile(project/"antt-project.json", work/"antt-project.json")
    shutil.copyfile(HERE/"FetchSlide.antt", work/"src/FetchSlide.antt")
    lib = work/"src/Lib.antt"
    src = lib.read_text()
    # Read test parameters only. Each must typecheck against entry-evidence.
    declaration = next(line for line in src.splitlines() if line.startswith("pub entry-evidence :"))
    pc, dst, trap, sub, c, arg = declaration.split()[-6:]
    value = int(arg) - int(c) if sub == "true" else int(arg) + int(c)
    args = f"{arg} {pc} {dst} {sub} {c} {trap}"
    if "pub mod FetchSlide" not in src:
        src = "pub mod FetchSlide\n" + src
    src = src.replace("abbrev pub groups :", """
from Validate.FetchSlide use MappedCall, mappedCall, shiftedFetch, shifted, Rebased
from ValidateLeaf.Caller use runCall, advance
from ValidateLeaf use cpu
from std.Option use some

abbrev pub groups :""")
    src += f"""
pub all-slides : MappedCall {args}
all-slides =
    let e = entry-evidence in
    mappedCall {args} e.15 e.0.12 e.14 e.0.11 e.8 e.9 e.10 e.0.6 e.0.7 e.0.8 e.0.9 e.0.10
"""
    negative = {}
    for i, z in enumerate((16384, 0x40000000)):
        p, d, t = (int(v)+z for v in (pc, dst, trap))
        caller = f"(shiftedFetch {z} {p} 15)"
        leaf = f"(shiftedFetch {z} {d} 17)"
        sent = f"(advance 8 {p} {caller} 3888 (cpu 0 4096 1234 5678 0 1 true (λ _. 13)))"
        ret = f"(runCall {p} {d} {caller} {leaf} 3888 4096 1234 5678 0 1 true (λ _. 13))"
        src += f"""
pub moved-{i} : Rebased {args} {z}
moved-{i} = all-slides {z} refl omega

pub concrete-{i} : ({sent}.lr ≡ {p+36}) × ({sent}.pc ≡ {d}) ×
    ({ret}.acc ≡ {value}) × ({ret}.pc ≡ 5678) × (shifted {z} {t} ≡ some 0xd4200000)
concrete-{i} = (refl, refl, refl, refl, refl)
"""
        if i == 0:
            for label, expr, bad in [
                    ("link", sent+".lr", int(pc)+36), ("target", sent+".pc", int(dst)),
                    ("result", ret+".acc", value ^ 1), ("outer", ret+".pc", p+36),
                    ("unaligned", f"shifted {z} {t+1}", "some 0xd4200000"),
                    ("stale", f"shifted {z} {trap}", "some 0xd4200000")]:
                key = "bad-slide-"+label
                negative[key] = f"pub {key} : {expr} ≡ {bad}\n{key} = refl\n"
    for label, z in (("odd", 1), ("overflow", 2**64)):
        key = "bad-slide-"+label
        negative[key] = f"pub {key} : Rebased {args} {z}\n{key} = all-slides {z} refl omega\n"
    lib.write_text(src)
    run(work)
    lib.write_text(src + "\n".join(negative.values()))
    run(work, negative)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="retained M7-validate entry project")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        exercise(args.project, Path(tmp))
