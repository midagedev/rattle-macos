#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check StartupData and StartupMemory on a retained Validate tree, optionally with batched bad claims."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
CASES = {
    "readonly": "permissions 3 1 0 1 0 ≡ true",
    "executable": "permissions 7 7 0 1 0 ≡ true",
    "protected": "permissions 3 3 16 1 0 ≡ true",
    "regular": "permissions 3 3 0 0 0 ≡ true",
    "offset": "permissions 3 3 0 1 16 ≡ true",
    "short": "placed bss base (end-bss - 1) ≡ true",
    "overlap": "placed bss (base + 1) stop ≡ true",
    "tables": "bounds < settings + settings-size",
    "bounds": "end-bss < bounds + bounds-size",
    "text": "start < address + text-size",
    "dirty": "initial 16384 (λ _. 255) (bounds + 16384 + 47) ≡ 255",
    "size": "stores 16384 (λ _. 255) (settings + 16384 + 11) ≡ 0",
    "thread": "stores 16384 (λ _. 255) (settings + 16384 + 16) ≡ 0",
    "swap": "(head 16384 (λ _. 0)).regs 3 ≡ settings + 16384",
}


def verify(staged, negative):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        src = root / "src"
        # The validator uses absolute mounts. Preserve the original project's sources.
        shutil.copyfile(staged / "antt-project.json", root / "antt-project.json")
        shutil.copytree(staged / "src", src)
        lib = src / "Lib.antt"
        modules = lib.read_text().splitlines()
        for name, dep in [("StartupData", "Startup"), ("StartupMemory", "StartupData")]:
            shutil.copyfile(HERE / f"{name}.antt", src / f"{name}.antt")
            if f"pub mod {name}" not in modules:
                modules.insert(modules.index(f"pub mod {dep}") + 1, f"pub mod {name}")
        expected = set()
        if negative:
            # Importing the positive suite in the same invocation avoids duplicating work.
            modules.insert(modules.index("pub mod StartupMemory") + 1, "pub mod BadData")
            module = "BadData"
            text = """from Prim.Native.Nat use ℕ, ◌+◌, ◌-◌, ◌<◌
from std.Bool use true
from std.Path use ◌≡◌, refl
from Validate.Startup use head
from DarwinMemory use store
from Validate.StartupMemory use initial, stores, PageFit
from Validate.Machine use address, text-size
from Validate.StartupData use permissions, placed, bss, base, end-bss, start, stop,
    settings, settings-size, bounds, bounds-size, layout, DataLayout

pub good-fit : PageFit 16384
good-fit = ((refl, omega, omega), refl, omega)

pub good-thread : stores 16384 (λ _. 255) (settings + 16384 + 16) ≡ 255
unfolding store
good-thread = refl

pub good-size : stores 16384 (λ _. 255) (settings + 16384 + 11) ≡ 16
unfolding store
good-size = refl

pub good-slide : DataLayout 16384
good-slide = layout 16384 (refl, omega, omega)
"""
            for label, claim in CASES.items():
                name = "bad-" + label
                expected.add(name)
                proof = "refl" if "≡" in claim else "omega"
                unfold = "unfolding store\n" if "stores" in claim else ""
                text += f"\npub {name} : {claim}\n{unfold}{name} = {proof}\n"
            (src / "BadData.antt").write_text(text)
        else:
            module = "StartupMemory"
        lib.write_text("\n".join(modules) + "\n")
        result = subprocess.run(
            [os.environ.get("ANTT", "antt"), "check", "-j", "1", "--no-cache",
             "--no-advice", f"src/{module}.antt"], cwd=root, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        errors = set(re.findall(r"in `(bad-[a-z-]+)`", result.stdout))
        if (result.returncode != int(negative) or errors != expected
                or f"{len(expected)} rejected, 0 with holes" not in result.stdout):
            raise RuntimeError(result.stdout)
        print(result.stdout.splitlines()[-1].split(";")[0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("staged", type=Path)
    parser.add_argument("--negative", action="store_true")
    args = parser.parse_args()
    verify(args.staged, args.negative)
