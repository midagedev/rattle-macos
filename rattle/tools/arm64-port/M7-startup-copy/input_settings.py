# SPDX-License-Identifier: Apache-2.0
"""Install the optional final RAM certificate after StartupCopy."""
from pathlib import Path

HERE = Path(__file__).resolve().parent


def stage(src, lib):
    if not {"pub mod StartupData", "pub mod StartupMemory"} <= set(lib.splitlines()):
        raise ValueError("stage StartupData and StartupMemory first")
    marker = "pub mod StartupCopy\n"
    if lib.count(marker) != 1 or "pub mod StartupSettings" in lib.splitlines():
        raise ValueError("expected one StartupCopy module and no StartupSettings")
    (src / "StartupSettings.antt").write_bytes((HERE / "StartupSettings.antt").read_bytes())
    return lib.replace(marker, marker + "pub mod StartupSettings\n")
