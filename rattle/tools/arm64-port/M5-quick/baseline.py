# SPDX-License-Identifier: Apache-2.0
"""Keep dev artifacts and cap specialization at zero on Macs without ARM Quick."""
from pathlib import Path
import sys

tree = Path(sys.argv[1]).resolve() / "tree"
if (tree / ".git").exists() or not (tree / "rattle/tools/release/build-native.sh").is_file():
    raise SystemExit("expected a fresh native build archive")
config = tree / "rattle/compiler/cli/rattle/src/config.rt"
source = config.read_text()
# Cover both separate crates and dev builds with a whole library. At zero
# fuel the existing dev policy emits baseline and skips library optimization.
for name in ("dev", "dev_over_optimized_library"):
    anchor = f"        Level::Dev => Config::{name}(arguments.fuel.unwrap_or(DEFAULT_FUEL)),"
    if source.count(anchor) != 1:
        raise SystemExit(f"unexpected dev configuration for {name}")
    source = source.replace(anchor, """        Level::Dev if arguments.target == resolve::BuildTarget::Arm64Macos => Config::dev(0),
""" + anchor)
config.write_text(source)
