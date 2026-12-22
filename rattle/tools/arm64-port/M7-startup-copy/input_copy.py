# SPDX-License-Identifier: Apache-2.0
"""Install the copy certificate after the StartupPolicy layout check."""
from pathlib import Path

HERE = Path(__file__).resolve().parent


def stage(src, lib):
    marker = "pub mod StartupPolicy\n"
    if lib.count(marker) != 1 or "pub mod StartupCopy" in lib.splitlines():
        raise ValueError("expected one StartupPolicy module and no StartupCopy")
    (src / "StartupCopy.antt").write_bytes((HERE / "StartupCopy.antt").read_bytes())
    return lib.replace(marker, marker + "pub mod StartupCopy\n")
