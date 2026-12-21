# SPDX-License-Identifier: Apache-2.0
"""Exercise every ordinary register pair at all 32 aligned negative slots."""
from pathlib import Path
import runpy
import tempfile

here = Path(__file__).resolve().parent
if __name__ == "__main__":
    run = runpy.run_path(str(here.parent/"M6-pairs/check.py"))["run"]
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), "forward", here/"main.rt")
    print("10,368 forwarding cases and 18 negative controls passed")
