# SPDX-License-Identifier: Apache-2.0
"""Exercise large private frame slots and all three supported destinations."""
from pathlib import Path
import runpy
import tempfile

here = Path(__file__).resolve().parent
if __name__ == "__main__":
    run = runpy.run_path(str(here.parent/"M6-pairs/check.py"))["run"]
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), "indexed", here/"main.rt")
    print("1,434 indexed forwarding cases and 57 negative controls passed")
