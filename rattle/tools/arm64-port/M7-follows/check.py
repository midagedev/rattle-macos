# SPDX-License-Identifier: Apache-2.0
"""Check the original `Follows` for an ARM64 chip, then break the encoding."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

here = Path(__file__).resolve().parent
mount = here.parents[2] / "build/mounts/assembler"


def between(text, start, end, new):
    i = text.index(start)
    return text[:i] + new + (text[text.index(end, i):] if end else "")


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    shutil.copytree(mount / "src", root / "src")
    config = json.loads((mount / "antt-project.json").read_text())
    config["mounts"] = {k: "." if v == "." else str((mount / v).resolve()) for k, v in config["mounts"].items()}
    (root / "antt-project.json").write_text(json.dumps(config))
    specs = root / "src/specs"
    # Only the bytes and the covered forms change here.
    text = (specs / "Encoding.antt").read_text()
    text = between(text, "abbrev pub InRange", "abbrev pub xmm_number", (here / "src/Forms.txt").read_text() + "\n")
    text = between(text, "unfoldable pub encode", None, (here / "src/Words.txt").read_text())
    for old, new in [("Integer use ℤ", "Integer use ℤ, negsuc, pos"), ("from Prim.Native.Nat use ℕ,", "from Prim.Native.Nat use suc, zero, ℕ,"),
                     ("std.Bool use Bool, not,", "std.Bool use Bool, cond, false, true, not,"),
                     ("from std.List use []", "from std.Logic use ◌⊎◌\nfrom std.Path use ◌≡◌\nfrom std.List use List, []")]:
        if text.count(old) != 1:
            raise ValueError(old)
        text = text.replace(old, new)
    encoding = specs / "Encoding.antt"
    encoding.write_text(text)
    shutil.copy(here / "src/Arm64.antt", specs)
    # Plain loads and stores are atomic on x86. On ARM64 that takes LDAR and STLR.
    follows = specs / "Follows.antt"
    original = follows.read_text()
    changed = original
    for line in ("Suits _ (Mov _ (Mem _)) = Unit\n", "Suits _ (Load _ _ _) = Unit\n", "Suits _ (Store _ _ _) = Unit\n"):
        if changed.count(line) != 1:
            raise ValueError(line)
        changed = changed.replace(line, "")
    follows.write_text(changed)
    index = root / "src/specs.antt"
    index.write_text(index.read_text() + "pub mod Arm64\n")

    def check(name):
        run = subprocess.run([os.environ["ANTT"], "check", "--no-cache", "-j", "1", f"src/specs/{name}.antt"],
                             cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return run.returncode, run.stdout

    for name in ("Lemmas/Running", "Arm64"):
        code, output = check(name)
        if code or " 0 rejected, 0 with holes" not in output:
            raise SystemExit(output[:2000])
        print(f"Accepted {name}", flush=True)
    for old, new in [("65536 * home from + home r", "65536 * home r + home from"), ("0xAA0003E0", "0xAA2003E0"),
                     ("0x14000000 + (distance + 4) % 2 ^ 28", "0x14000000 + distance % 2 ^ 28"), ("home Rax = 6", "home Rax = 7"),
                     ("0x9BC07CD0", "0x9B407CD0"), ("0xAA1003E2", "0xAA1003E6"),
                     ("code_of Below = 3", "code_of Below = 2"), (", 0xD500401F ]", " ]"),
                     ("65537 * home r + 4096 * code_of c + 32 * home from", "65536 * home from + 4096 * code_of c + 33 * home r"),
                     ("% 2 ^ 21 / 4 * 32", "% 2 ^ 20 / 4 * 32"),
                     ("transfer 1 width r a", "transfer 0 width r a"), ("transfer 0 width r a", "transfer 1 width r a"),
                     ("size_of Bits32 = 2", "size_of Bits32 = 3"), ("= 511 - n", "= 512 - n"),
                     ("/ 2 ^ size_of width) 4096", "/ 2 ^ size_of width) 8192"), ("0x38000000", "0x38200000"),
                     ("0xF2800000", "0xD2800000"), ("0x92800000", "0xD2800000"),
                     ("2 ^ 64 - (n + 1)", "2 ^ 64 - n"), ("(kept d v 1 2)", "(kept d v 1 1)"),
                     ("0xD2800000 + 32 * (v", "0x92800000 + 32 * (v"),
                     ("words_of (CallIndirect r) = [ 0x100000B1", "words_of (CallIndirect r) = [ 0x10000091"),
                     ("words_of (Relative Call distance) = [ 0x100000B1, 0xD10023FF", "words_of (Relative Call distance) = [ 0x100000B1, 0xD10043FF"),
                     ("0x94000000", "0x14000000"), ("0xD63F0000", "0xD61F0000"),
                     ("0xF940021E", "0xF9400210"), ("0x910023FF", "0x910043FF")]:
        if text.count(old) != 1:
            raise ValueError(old)
        encoding.write_text(text.replace(old, new))
        code, output = check("Arm64")
        if code != 1 or "rejected" not in output:
            raise SystemExit(f"accepted {new}")
        print(f"Rejected {new}", flush=True)
    encoding.write_text(text)
    follows.write_text(original)
    code, output = check("Arm64")
    if code != 1 or "rejected" not in output:
        raise SystemExit("accepted plain loads and stores as atomic")
    print("Rejected plain loads and stores as atomic", flush=True)
