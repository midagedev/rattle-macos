# SPDX-License-Identifier: Apache-2.0
"""Check native O3 selection and preserve nearby non-matches."""
import argparse
from pathlib import Path
import sys
import subprocess
import tempfile

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent/"M6-logic"))
from masks import build


def run(work, old, current, bic):
    text = (here/"source.rt").read_text().replace("pub fn ", "#[inline(never)]\nfn ")
    names = [line[3:].split("(")[0] for line in text.splitlines() if line.startswith("fn ")]
    checks = []
    for i, name in enumerate(names):
        top = 2**(32 if name.endswith("32") else 64)-1
        for x in (0, 1, top//3, top):
            for y in (0, 1, top//5, top):
                expected = x & y if name == "other" else x & (x ^ y) if name == "changed" else x
                checks.append(f"if {name}({x}, {y}) != {expected} {{ return {i+1}; }}")
    src = work/"absorption.rt"
    src.write_text(text+"\nfn main() -> u8 {\n"+"\n".join(checks)+"\n42\n}\n")
    build(work, current, "baseline", src, names)
    if old is not None:
        before = build(work, old, "control", src, names)
    after = build(work, current, "native", src, names)
    symbols = subprocess.check_output(["nm", "-n", work/"native.o"], text=True)
    for name in names:
        b = after[name]
        selected_bic = bic and name == "changed"
        if not name.startswith("keep_") and not selected_bic:
            if old is not None and before[name] != b:
                raise ValueError(("changed unrelated function", name))
            continue
        labels = {row.split()[2]: row.split()[0] for row in symbols.splitlines()
                  if len(row.split()) == 3 and row.split()[2] in ("app::"+name, "app::"+name+".thunk")}
        if len(labels) != 2 or len(set(labels.values())) != 1:
            raise ValueError(("unexpected thunk address", name, labels))
        if any(w >> 26 == 37 or w & 0xfffffc1f == 0xd63f0000 for w in b):
            raise ValueError(("extra call", name))
        move = 0x2a0003e0 if name.endswith("32") else 0xaa0003e0
        tail = [0x8a210000 if selected_bic else move, 0x14000001, 0xaa0003e6, 0x910003bf, 0xa8c17bfd, 0xd65f03c0]
        if b[7:] != tail:
            raise ValueError((name, list(map(hex, b))))
        if old is not None:
            a = before[name]
            if a[:7] != b[:7] or len(a) <= len(b):
                raise ValueError((name, list(map(hex, a)), list(map(hex, b))))
            print(name, len(a), "->", len(b), "words")
    print(len(checks), "calls per mode, four MOV leaves" + (" and one BIC" if bic else ""))
    if old is not None:
        print(3 if bic else 4, "unchanged controls")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("old", type=Path, nargs="?", help="optional pre-selection O3 control")
    parser.add_argument("current", type=Path)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--bic", action="store_true", help="also require the later BIC selection")
    args = parser.parse_args()
    if args.work:
        args.work.mkdir()
        run(args.work, args.old, args.current, args.bic)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            run(Path(tmp), args.old, args.current, args.bic)
