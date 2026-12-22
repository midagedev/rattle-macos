# SPDX-License-Identifier: Apache-2.0
"""Check which theorems reached the compiled native proof, and record their artifacts."""
import os
from pathlib import Path
import sys

from prelude import digest

PORT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PORT / "M7-parse-all"))
from check_parses import check, sealed
from coverage_pages import pages_source


def expected(report):
    lib = {"verified-index", "trap-site"}
    typed = {"proved-replay"}
    for i in range(len(report["functions"])):
        lib.update((f"evidence-{i}", f"agreement-{i}"))
        typed.update((f"parsed-{i}", f"typed-{i}"))
    required = {"VIntegrity": {"verified-sum"}, "VLib": lib, "VTyped": typed}
    if report.get("crates"):
        required["VCrates"] = {f"crate-{i}" for i in range(len(report["crates"]))}
    if "entry" in report:
        lib.update(("entry-evidence", "entry-agreement", "entry-outcomes", "through-wrapper"))
        typed.update(("parsed-entry", "typed-entry", "program-outcomes", "checked-start",
                      "entry-value", "concrete-start", "signed-exit"))
        required.update(VLoad={"loaded"}, VBundle={"same", "initialized"}, VStartup={"startup"},
                        VStartupData={"layout"}, VPreserve={"finish", "trace", "edges-checked"})
    return required


def inspect(work, report, verdict, executable):
    """The kernel checks the proofs. This additional inventory catches missing outputs."""
    checker = os.environ.get("ANTT", str(PORT.parents[1] / "build/cargo-mac/release/antt"))
    if (work / "VImage.antt").read_text() != pages_source(executable.read_bytes()):
        raise ValueError("staged pages differ from the supplied executable")
    check(work, verdict, checker)
    required = expected(report)
    for module, names in required.items():
        missing = names - sealed(work, module, checker)
        if missing:
            raise ValueError(f"missing compiled {module} proofs: {sorted(missing)}")
    cache = work / "mir.contracts.cache"
    return {name: digest(cache / f"Rattle-mir-specs.{name}.oantt")
            for name in ("VParsed", "VReplay", *required)}
