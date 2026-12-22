# SPDX-License-Identifier: Apache-2.0
"""Check which theorems reached the compiled native proof, and record their artifacts."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys

from prelude import digest

PORT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PORT / "M7-parse-all"))
from check_parses import check, sealed
from coverage_pages import pages_source


def verdict_modules(verdict, entry, units):
    """Pin the verdict, split quotation modules and selected contracts."""
    cache = verdict.with_name(verdict.name + ".cache")
    files = {p.name: digest(p) for p in sorted(cache.glob("*.oantt"))}
    if "Program.oantt" not in files or not any(k.startswith("Quoted-") for k in files):
        raise ValueError("missing retained verdict modules")
    if entry:
        crates = {entry["name"].split("::")[0], entry["callee"].split("::")[0]}
    else:
        crates = {u.path.stem for u in units if u.path.suffix == ".typing"}
    for crate in sorted(crates):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", crate):
            raise ValueError("invalid contract crate")
        root, = {u.path.parent for u in units if u.path.stem == crate}
        folder = root / (crate + ".contracts.cache")
        module = f"Rattle-{crate}-contracts"
        for path in sorted(folder.glob(module + "*.oantt")):
            files["contracts/" + crate + "/" + path.name] = digest(path)
    return files


def theorems(units):
    paths = dict.fromkeys(u.path for u in reversed(units))
    return [{"name": path.name, "sha256": digest(path)} for path in paths]


def match_replay(fresh, report, compiler_sha):
    """Both the signed build and the replay must refer to this same verdict."""
    modules = {Path(k).stem: v for k, v in report["verdict_modules"].items() if "/" not in k}
    raw = json.dumps(modules, sort_keys=True, separators=(",", ":")).encode()
    if (fresh["mir_sha256"] != report["verdict_sha256"]
            or fresh["compiler_sha256"] != compiler_sha
            or fresh["program_sha256"] != modules["Program"]
            or fresh["module_count"] != len(modules)
            or fresh["inventory_sha256"] != hashlib.sha256(raw).hexdigest()):
        raise ValueError("replayed verdict differs from staged evidence")


def expected(report):
    lib = {"verified-index", "trap-site"}
    typed = {"proved-replay"}
    for i in range(len(report["functions"])):
        lib.update((f"evidence-{i}", f"agreement-{i}"))
        typed.update((f"parsed-{i}", f"typed-{i}"))
    required = {"VIntegrity": {"verified-sum"}, "VLib": lib, "VTyped": typed}
    if report.get("crates"):
        required["VCrates"] = {f"crate-{i}" for i in range(len(report["crates"]))}
    if report.get("object_prefix", {}).get("functions"):
        required["VManyModel"] = {"load-all"}
        required["VManyLayout"] = {"indexed", "evidence", "layout-ok", "loaded"}
        required["VManySelected"] = {"selected"} | {f"selected-{i}" for i in range(len(report["functions"]))}
        required["VFetchSlide"] = {"sameFetch", "span"}
    if "sequence" in report:
        calls = report["sequence"]["calls"]
        if not calls or "VManySelected" not in required or "entry" in report:
            raise ValueError("missing sequence or ambiguous validation mode")
        required.update(
            VLoad={"loaded"}, VBundle={"same", "initialized"},
            VExitClaim={"schedule", "possible", "initialized", "ensures", "verified-exit"},
            VUniqueResults={"unique", "classify"}, VUniqueInitial={"initial-clean"},
            VSequenceProof={"entry-index", "entry-site", "grouped", "exact-entry", "bound-calls", "references"},
            VSequenceRun={"slots", "returns", "walk", "execute"},
            VSequenceDecoded={"parsed", "entry-decoded", "execute-entry"},
            VSequenceEnter={"admit", "main", "locate", "found", "child"},
            VSequencePath={"follow", "path", "linked"}, VSequenceClaim={"certify", "realized", "post"},
            VSequenceJoin={"with-directory", "any-base", "any-post", "loaded-return",
                           "linked-check", "linked-return", "linked-post"},
            VOracle={"run-ok", "initial-writes", "finish", "pair-end", "select-end"},
            VOracleMapped={"interval", "exact", "same-run", "mapped"},
            VSequenceARM={"checked", "target", "guarded", "validated"},
            VSequenceArmRun={"passed", "completes", "restore-frame", "completed"},
            VSequenceArmMapped={"indexed", "all-sites", "relocated", "dispatched", "completes", "completed"},
            VSequenceReturn={"exact", "executed"}, VSequenceMappedReturn={"mapped-execution"},
            VSequenceResult={"restored", "agreement", "ensures"},
            VSequenceLeaf={"meanings", "certified-machines"}, VSequenceAdmit={"enterable"})
        for i in range(len(calls)):
            required["VSequenceLeaf"].update((f"allowed-{i}", f"meaning-{i}"))
            required["VSequenceAdmit"].add(f"enterable-{i}")
    if "entry" in report:
        lib.update(("entry-evidence", "entry-agreement", "entry-outcomes", "through-wrapper",
                    "laid-out", "through-launch", "sample-launch"))
        typed.update(("parsed-entry", "typed-entry", "program-outcomes", "checked-start",
                      "path-run", "can-return", "known-result", "unique-run", "only-result",
                      "entry-value", "concrete-start", "signed-exit", "checked-launch", "example-launch"))
        required.update(VLoad={"loaded"}, VBundle={"same", "initialized"}, VStartup={"startup"},
                        VObjectCall={"objects", "resolved"}, VObjectIndex={"indexed"},
                        VObjectChecks={"checks"},
                        VUniqueInitial={"initial-clean"}, VUniqueResults={"unique", "classify"},
                        VExitClaim={"schedule", "possible", "initialized", "ensures", "verified-exit"},
                        VStartupData={"layout"}, VStartupMemory={"mapped", "prepared"},
                        VPreserve={"finish", "trace", "edges-checked", "frameSaved"})
        if report["entry"].get("twice"):
            required["VUniqueTwice"] = {"twice"}
            required.update(VTwo={"validateCall", "validateMemory", "secondGuard"},
                            VTwoCalls={"success", "sequence"}, VTwice={"entry-sound"},
                            VFetchTwo={"mappedCall"}, VProgramTwice={"execute"},
                            Probe={"parse-main-twice"})
        elif "second" in report["entry"]:
            required["VUniquePair"] = {"pair"}
        else:
            required["VUniqueOne"] = {"one"}
        if report["entry"].get("darwin_stack_suffix"):
            lib.update(("through-helper", "through-error"))
            typed.add("checked-helper")
            required["VStartupHelper"] = {"success", "failure", "returned"}
        if report["entry"].get("darwin_stack_prefix"):
            required["VStartupPrefix"] = {"image", "paths", "external", "request", "region",
                                          "preserved-inputs", "accesses", "frames", "back",
                                          "suffix-return", "error-return"}
        if report["entry"].get("darwin_stack_policy"):
            typed.update(("checked-policy", "checked-live", "checked-concrete-live"))
            lib.update(("through-live", "launch-env", "concrete-live"))
            required["VStartupLive"] = {"sample-world", "advance", "text-byte", "output"}
            typed.update(("checked-saves", "checked-concrete-saves"))
            lib.update(("through-saves", "saved-image", "concrete-saves", "save-lower-post"))
            required["VStartupSaves"] = {"pairs", "bounded", "entered", "retained", "decoded",
                                         "restored", "callee-saved", "clear-sample", "clear-pre"}
            required["VStartupPolicy"] = {"linked", "control", "calls", "loop", "offsets",
                                          "copies", "names", "constants", "accepted", "sources",
                                          "policy-return", "policy-error", "reason"}
            required["VStartupCopy"] = {"verified", "vectors", "facts", "table", "copied",
                                        "finished", "inside", "outside", "apart"}
            required["VStartupSettings"] = {"installed", "preserve", "fields", "list-kept",
                                            "bounds-kept", "retain", "unchanged", "valid"}
        if report["entry"].get("object_layout"):
            typed.add("loaded-launch")
            required["VObjectLayout"] = {"layout-ok", "forced", "load"}
        if report["entry"].get("object_recipes"):
            typed.add("bound-launch")
            required["VObjectRecipes"] = {"recipes", "rebase-loaded", "after-binding"}
        if report["entry"].get("startup_stubs"):
            required["VStartupBindings"] = {"bindings-ok", "settings-intact", "bound"}
            required["VStartupStubs"] = {"certified", "stubs", "dispatch", "linked"}
            required["VStartupRegisters"] = {"registers", "via", "valid", "single"}
            required["VBoundWorld"] = {"bound-world", "sample-bound", "ready-valid", "above-frame",
                                       "bound-pointers", "bound-got", "post-bindings"}
            required["VFinal"] = {"same-return", "validated", "sample-launch", "status-ensures", "upstream-ensures"}
        if report["entry"].get("quoted_verdict"):
            required["VVerdictLink"] = {"installed-entry", "installed-leaf", "quoted-outcome",
                                        "relink-functions", "same-bodies", "upstream-lookup", "upstream-result",
                                        "upstream-path", "consume-claim", "consume-verified"}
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
