# SPDX-License-Identifier: Apache-2.0
"""Optional helper frame proof after the one-memory entry."""
from pathlib import Path

HERE = Path(__file__).resolve().parent

IMPORTS = """from Validate.StartupSaves use pushed as push-frame, entered as save-entered,
    Clear as ClearInputs, Foreign as SaveFrame, returned as save-returned,
    restored as save-restored, clear-sample as save-clear, exact as save-exact
from Validate.StartupLive use old as save-old
from Validate.StartupSaves use lower as save-lower
from Validate.Startup use entry as startup-entry
from DarwinMemory use after as past-store
from std.Path use sym as save-sym, subst as save-subst
"""


def stage(src, lib, top):
    result = top["result"]
    if type(result) is not int or not 0 <= result < 256:
        raise ValueError("expected a checked byte result")
    marker = "pub mod StartupLive\n"
    if (lib.count(marker) != 1 or "pub mod StartupSaves" in lib.splitlines()
            or "pub through-live :" not in lib):
        raise ValueError("stage StartupLive first")
    (src / "StartupSaves.antt").write_bytes((HERE / "StartupSaves.antt").read_bytes())
    extra = (HERE / "SaveLaunch.antt").read_text().replace("RETURN_BYTE", str(result))
    return lib.replace(marker, marker + "pub mod StartupSaves\n" + IMPORTS) + "\n" + extra


TYPED_IMPORTS = """from Rattle.mir.specs.VLib use SavedResult, through-saves
from Rattle.mir.specs.VStartupSaves use pushed as push-frame, entered as save-entered,
    Clear as ClearInputs, Foreign as SaveFrame, returned as save-returned,
    clear-sample as save-clear, exact as save-exact
"""


def typed():
    """Append after TypedLive with TYPED_IMPORTS in the typed header."""
    return (HERE / "TypedSaves.antt").read_text()
