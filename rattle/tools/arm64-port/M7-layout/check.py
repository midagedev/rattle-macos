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
    imports = ("from std.Option use Option, some, none\nfrom Prim.Native.Nat use ◌%◌\n"
               "from native.Bool use ltb\nfrom std.Bool use true, false\n")
    start = None
    extra = []
    if trace:
        config["mounts"]["A64Steps"] = str(steps)
        imports += "from A64Steps use State, at, execute, target26, resume\n"
        symbols = subprocess.check_output(["nm", exe], text=True)
        address, = re.findall(r"^([0-9a-fA-F]+) [Tt] _start$", symbols, re.M)
        start = int(address, 16)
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
    body = imports + (here/"Lib.antt").read_text() + "\n" + (here/"Segment.antt").read_text() + "\n"
    body += facts(exe.read_bytes(), expected, trace, checked=True, start=start) + "\n"
    path.write_text(body)
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", src]
    subprocess.run(cmd, check=True)
    first = re.search(r"image pos = cond \(eqb pos [0-9]+\) ([0-9]+) ", body)
    corrupt = first[0][:first.start(1)-first.start()] + str(int(first[1]) ^ 1) + " "
    main = re.search(r"translate [0-9]+ [0-9]+ slide [0-9]+ ≡ [0-9]+ \+ slide\)", body)
    tests = [
        (main[0], main[0][:-1] + " + 4)", "main-entry"),
        ("eqb initial 5", "eqb initial 1", "checked-fetch"),
        ("eqb maximum 5", "eqb maximum 7", "checked-fetch"),
        ("(pc % 4) 0", "(pc % 4) 2", "checked-fetch"),
        ("vm + slide + bytes ≤ pc + 3 →", "vm + slide + bytes ≤ pc + 4 →", "no-tail-fetch"),
        *extra,
        (first[0], corrupt, "fetch-0"),
        ("pc - (vm + slide)", "pc - vm", "fetch-at"),
        ("(pos - file)", "(pos - file) + 1", "map-section"),
        ("off + size ≤ file + bytes →", "off + size ≤ file + bytes + 1 →", "map-section"),
        ("left + size ≤ right →", "left + size ≤ right + 1 →", "disjoint"),
    ]
    # Keep the positive declarations intact. Each mutation gets a private
    # copy of its lemma and any intervening definitions in the same module.
    # All expected failures must be reported independently in that pass.
    decls = {match[1]: match[0] for match in re.finditer(
        r"^(?:abbrev )?pub ([\w-]+) :.*?(?=^(?:abbrev )?pub |\Z)", body, re.M | re.S)}
    copies = []
    labels = []
    for index, (old, new, claim) in enumerate(tests):
        if body.count(old) != 1:
            raise ValueError(old)
        source, = (name for name, text in decls.items() if old in text)
        names = [source]
        if source == "translate":
            names.append("Mapped")
        if claim != source:
            names.append(claim)
        prefix = f"mutant-{index}-"
        variant = "\n".join(decls[name] for name in names).replace(old, new)
        pattern = r"(?<![\w-])(" + "|".join(names) + r")(?![\w-])"
        copies.append(re.sub(pattern, lambda hit: prefix + hit[0], variant))
        labels.append(prefix + claim)
    path.write_text(body + "\n" + "\n".join(copies))
    bad = subprocess.run([*cmd[:-1], "--no-advice", path], capture_output=True, text=True)
    report = bad.stdout + bad.stderr
    missing = [name for name in labels if f"in `{name}`" not in report]
    if bad.returncode != 1 or missing:
        raise ValueError((missing, report[:900]))
    for _, new, _ in tests:
        print("Rejected", new, flush=True)
