# SPDX-License-Identifier: Apache-2.0
"""Check a sequence of direct calls against retained MIR and linked words."""
from pathlib import Path
import re
import runpy

PORT = Path(__file__).resolve().parent.parent


def natural(text, bits):
    if not re.fullmatch(r"0|[1-9][0-9]*", text) or int(text) >= 1 << bits:
        raise ValueError(f"expected u{bits} literal")
    return int(text)


def manifest(text):
    """Parse the fixture subset so it can be compared with independent MIR evidence."""
    lines = [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("//")]
    if lines[:1] == ["#![total]"]:
        lines = lines[1:]
    if len(lines) < 4 or lines[0] != "fn main() -> u8 {" or lines[-1] != "}":
        raise ValueError("expected a nonempty sequence in main")
    calls = []
    for line in lines[1:-2]:
        branch = re.fullmatch(r"if (.+) \{ return ([0-9]+); \}", line)
        if not branch:
            raise ValueError("unsupported test branch")
        error = natural(branch[2], 8)
        for condition in branch[1].split(" || "):
            test = re.fullmatch(r"([A-Za-z_]\w*::[A-Za-z_]\w*)\(([0-9]+(?:, [0-9]+)?)\) != (true|false|[0-9]+)",
                                condition, re.ASCII)
            if not test:
                raise ValueError("unsupported comparison")
            args = [natural(arg, 64) for arg in test[2].split(", ")]
            expected = int(test[3] == "true") if test[3] in ("true", "false") else natural(test[3], 64)
            calls.append(dict(name=test[1], args=args, expected=expected, error=error))
    return dict(calls=calls, success=natural(lines[-2], 8))


def project(rows):
    """The projection that is also recoverable from the test source."""
    return dict(calls=[{key: t[key] for key in ("name", "args", "expected", "error")}
                       for t in rows["calls"]], success=rows["success"])


def stage(data, report, imports):
    names = report.get("object_prefix", {}).get("functions")
    if not names:
        raise ValueError("call sequences require a checked object layout")
    mir = runpy.run_path(str(PORT / "M7-sequence-mir/sequence_mir.py"))
    arm = runpy.run_path(str(PORT / "M7-sequence-arm/check.py"))
    leaf = runpy.run_path(str(PORT / "M7-sequence-leaf/sequence_leaf.py"))
    tests = report["sequence"]
    selected = {f["name"] for f in report["functions"]}
    if not {t["name"] for t in tests["calls"]} <= selected:
        raise ValueError("sequence includes a call outside the validation scope")
    source = mir["render"](data, report, tests)
    source["Oracle"] = (PORT / "M7-sequence-leaf/Oracle.antt").read_text()
    source["OracleMapped"] = (PORT / "M7-sequence-leaf/Mapped.antt").read_text()
    source.update(arm["render"](names, report["functions"], tests))
    source["SequenceArmRun"] = arm["run_source"](names)
    source["SequenceArmMapped"] = arm["mapped_source"](names, tests)
    modules = {"V" + name: imports(text) for name, text in source.items()}
    modules.update(mir["native"]())
    modules["VSequenceLeaf"] = leaf["render"](report, tests)
    modules["VSequenceAdmit"] = leaf["render_enter"](report, tests)
    modules["VSequenceJoin"] = mir["join_source"]()
    modules["VSequenceReturn"] = arm["run_join"](len(tests["calls"]))
    modules["VSequenceMappedReturn"] = arm["mapped_join"]()
    modules["VSequenceResult"] = (PORT / "M7-sequence/Result.antt").read_text()
    return modules
