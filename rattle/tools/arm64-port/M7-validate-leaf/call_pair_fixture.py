#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Create two separate entry fixtures, both using the validator's existing pair library."""
from pathlib import Path
import shutil
import sys


def fixture(base):
    sources = Path(__file__).resolve().parent.parent/"M7-validate"
    for name, left, right in [("diff", 231, 64), ("sum", 171, 58)]:
        dest = base/("call-pair-"+name)
        (dest/"app/src").mkdir(parents=True, exist_ok=True)
        shutil.copytree(sources/"pair", dest/"pair", dirs_exist_ok=True)
        shutil.copytree(sources/"entry/proofs", dest/"app/proofs", dirs_exist_ok=True)
        (dest/"crates").write_text("pair pair/src/lib.rt std\napp app/src/main.rt std pair\n")
        (dest/"app/src/main.rt").write_text(
            "// SPDX-License-Identifier: Apache-2.0\n#![total]\n\n"
            f"fn main() -> u8 {{ pair::{name}8({left}, {right}) }}\n")


if __name__ == "__main__":
    fixture(Path(sys.argv[1]))
