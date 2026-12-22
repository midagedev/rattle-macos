# SPDX-License-Identifier: Apache-2.0
"""Optional single-memory launch extension to an existing portable entry."""
from pathlib import Path

HERE = Path(__file__).resolve().parent

IMPORTS = """from Validate.StartupLive use Plan as InputPlan, World as InputWorld, Started as InputStarted,
    advance as input-advance, regs as input-regs, raw as input-raw, high as input-high,
    text as input-text, finished as input-finished, output as input-output, Output as InputOutput,
    sample as input-sample, sample-world as input-witness
from Validate.StartupPolicy use accepted as input-accepted
"""


def stage(src, lib, top):
    result = top["result"]
    if type(result) is not int or not 0 <= result < 256:
        raise ValueError("expected a checked byte result")
    marker = "pub mod StartupSettings\n"
    if (lib.count(marker) != 1 or "pub mod StartupLive" in lib.splitlines()
            or "pub helper-launch :" not in lib or "pub through-launch :" not in lib):
        raise ValueError("stage the entry, helper and StartupSettings before StartupLive")
    (src / "StartupLive.antt").write_bytes((HERE / "StartupLive.antt").read_bytes())
    extra = (HERE / "LiveLaunch.antt").read_text().replace("RETURN_BYTE", str(result))
    return lib.replace(marker, marker + "pub mod StartupLive\n" + IMPORTS) + "\n" + extra


TYPED_IMPORTS = """from Rattle.mir.specs.VLib use LiveResult, launch-env, through-live
from Rattle.mir.specs.VStartupLive use Plan as InputPlan, World as InputWorld,
    regs as input-regs, raw as input-raw, sample as input-sample, sample-world as input-witness
"""


def typed():
    """Append after Joined.antt, with TYPED_IMPORTS in the existing VTyped header."""
    return (HERE / "TypedLive.antt").read_text()
