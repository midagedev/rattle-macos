# SPDX-License-Identifier: Apache-2.0
"""Instantiate section bounds with a signed ARM64 Mach-O file."""
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile

from macho_facts import facts, trace_words

here = Path(__file__).resolve().parent


with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    if len(sys.argv) > 2:
        raise SystemExit("usage: check.py [signed executable]")
    if len(sys.argv) == 2:
        exe = Path(sys.argv[1]).resolve()
    else:
        exe = folder / "p"
        subprocess.run(["clang", "-arch", "arm64", "-x", "c", "-", "-o", exe], check=True,
                       input=b"int x=42; int y[3000]; int main(void){return x+y[1];}")
    subprocess.run(["codesign", "-v", exe], check=True)
    steps = here.parent / "M7-steps"
    config = json.loads((steps / "antt-project.json").read_text())
    config["name"] = "ImageLayout"
    config["mounts"] = {k: str((steps/v).resolve()) for k, v in config["mounts"].items()}
    expected, trace = trace_words(exe)
    imports = ""
    extra = []
    if trace:
        config["mounts"]["A64Steps"] = str(steps)
        imports = ("from A64Steps use State, at, execute, target26, resume\n"
                   "from std.Option use some\nfrom Prim.Native.Nat use ◌%◌\n")
        extra = [
            ("(s.pc + 4))", "(s.pc + 8))", "fetched-call"),
            (f"some (at s ({trace['entry']} + slide)", f"some (at s ({trace['entry'] + 4} + slide)", "fetched-call"),
            ("last.lr ≡ entered.lr", "last.lr ≡ entered.lr + 4", "fetched-return"),
            ("resume last (little mem last.pc)", "resume last (little mem (last.pc + 4))", "fetched-return"),
            ("little mem out.pc", "little mem (out.pc + 4)", "fetched-return"),
        ]
    (folder/"antt-project.json").write_text(json.dumps(config))
    src = folder/"src"
    src.mkdir()
    path = src/"Lib.antt"
    body = imports + (here/"Lib.antt").read_text() + "\n" + facts(exe.read_bytes(), expected, trace) + "\n"
    path.write_text(body)
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", src]
    subprocess.run(cmd, check=True)
    first = re.search(r"image pos = cond \(eqb pos [0-9]+\) ([0-9]+) ", body)
    corrupt = first[0][:first.start(1)-first.start()] + str(int(first[1]) ^ 1) + " "
    for old, new, claim in [
        *extra,
        (first[0], corrupt, "fetch-0"),
        ("pc - (vm + slide)", "pc - vm", "fetch-at"),
        ("(pos - file)", "(pos - file) + 1", "map-section"),
        ("off + size ≤ file + bytes →", "off + size ≤ file + bytes + 1 →", "map-section"),
        ("left + size ≤ right →", "left + size ≤ right + 1 →", "disjoint"),
    ]:
        if body.count(old) != 1:
            raise ValueError(old)
        path.write_text(body.replace(old, new))
        bad = subprocess.run(cmd, capture_output=True, text=True)
        if bad.returncode != 1 or f"in `{claim}`" not in bad.stdout + bad.stderr:
            raise ValueError((bad.stdout + bad.stderr)[:700])
        print("Rejected", new, flush=True)
