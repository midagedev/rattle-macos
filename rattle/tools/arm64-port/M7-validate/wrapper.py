# SPDX-License-Identifier: Apache-2.0
"""Build the contract fixture once and exercise the leaf publication gate."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
BUILD = HERE.parents[1] / "rattle-mac/build.sh"
LEAVES = "small medium high limit down less lower bottom".split()

# Replay only the outputs of the real proof driver from the successful build.
# Refusal tests exercise the wrapper and checker without rebuilding the library.
REPLAY = """#!/usr/bin/env python3
import os, shutil, sys
from pathlib import Path

if "--help" in sys.argv:
    print("--mir --objects --no-link --validation-inputs")
    sys.exit()
source = Path(os.environ["DRIVER_OUTPUT"])
dest = Path(sys.argv[sys.argv.index("--output") + 1])
shutil.copy2(source, dest)
shutil.copy2(source.with_name("objects.tsv"), dest.with_name("objects.tsv"))
if "--validation-inputs" in sys.argv and "BROKEN_INPUTS" in os.environ:
    manifest = Path(sys.argv[sys.argv.index("--validation-inputs") + 1])
    manifest.write_text(os.environ["BROKEN_INPUTS"])
if "OMIT_MIR" not in os.environ:
    shutil.copy2(str(source) + ".mir", str(dest) + ".mir")
"""


def run(out, flags, *, env, expected, reason, crates=HERE / "crates"):
    result = subprocess.run(["/opt/homebrew/bin/bash", BUILD, crates, "-o", out, *flags],
                            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    if result.returncode != expected or reason not in result.stdout:
        raise RuntimeError(f"unexpected result {result.returncode} for {flags}\n{result.stdout[-3200:]}")
    if expected and out.exists():
        raise RuntimeError(f"refused build left a program at {out}")
    if expected:
        print("Rejected", reason, flush=True)


def check(work, retained, inputs):
    env = os.environ.copy()
    if retained is None:
        out = work / "app"
        leaves = [word for name in LEAVES for word in ("--validate-leaf", "mylib::" + name)]
        run(out, leaves, env=env, expected=0, reason="Validated 8 selected")
        subprocess.run([out], check=True, timeout=10)
    else:
        out = retained.resolve(strict=True)
    directory = out.with_name(out.name + ".build")
    good = directory / "prove" / out.name
    if out.read_bytes() != good.read_bytes():
        raise ValueError("executable differs from the proof driver output")
    driver = work / "replay"
    driver.write_text(REPLAY)
    driver.chmod(0o700)
    env.update(RATTLE_PROVE=str(driver), DRIVER_OUTPUT=str(good))
    binary = work / "replica"
    leaf = ["--validate-leaf", "mylib::small"]
    # Custom --work, mixed argument order, more than one function and a
    # different output file name must keep the original signed bytes.
    custom = work / "work directory"
    run(binary, [*leaf, "--work", custom, "--prove", "--validate-leaf", "mylib::bottom"],
        env=env, expected=0, reason="Validated 2 selected")
    report, = list(custom.glob("validation.*/proof/report.json"))
    record = json.loads(report.read_text())
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    if (record["executable_sha256"] != digest or binary.read_bytes() != out.read_bytes()
            or [x["name"] for x in record["functions"]] != ["mylib::small", "mylib::bottom"]):
        raise ValueError("published binary or report mismatch")
    print("Published the exact file checked for both leaves", flush=True)
    # After a valid build there is a verdict in this same --work directory.
    run(binary, [*leaf, "--work", custom], env={**env, "OMIT_MIR": "yes"}, expected=5,
        reason="missing proof driver MIR")
    run(binary, [*leaf, "--validate-leaf", "mylib::nonexistent"], env=env, expected=5,
        reason="missing function mylib::nonexistent")
    run(binary, ["--validate-leaf", "app::main"], env=env, expected=5,
        reason="unsupported body for app::main")
    run(binary, leaf + leaf, env=env, expected=5, reason="distinct entry addresses")
    run(binary, leaf, env={**env, "ANTT": "/usr/bin/true"}, expected=5,
        reason="missing clean proof result")
    for flags in (leaf + ["--o3"], ["--o3"] + leaf):
        run(binary, flags, env=env, expected=5, reason="requires the ARM64 baseline backend")
    run(binary, leaf + ["--quick"], env=env, expected=1, reason="--quick cannot be combined")
    run(binary, leaf, env=env, expected=5, reason="requires an executable linked by the proof driver",
        crates=HERE.parents[2] / "tests/rattle-mac/prove-c.crates")
    run(binary, ["--validate-entry"], env=env, expected=5, reason="unsupported entry app::main")
    run(binary, ["--validate-entry", "--o3"], env=env, expected=5,
        reason="requires the ARM64 baseline backend")
    run(binary, ["--validate-typed", *leaf, "--work", custom], env=env, expected=5,
        reason="proof driver did not record the validation inputs")
    run(binary, [*leaf, "--validate-typed"], env={**env, "BROKEN_INPUTS": "relative\npaths\n"},
        expected=5, reason="expected absolute paths")
    run(binary, ["--validate-typed"], env={**env, "BROKEN_INPUTS": f"{work}\n{work}\n"},
        expected=5, reason="missing logic or std proof inputs")
    run(binary, ["--validate-typed", "--o3"], env=env, expected=5,
        reason="requires the ARM64 baseline backend")
    run(binary, ["--quick", "--validate-typed"], env=env, expected=1,
        reason="--quick cannot be combined")
    run(binary, ["--validate-crate", "mylib", "--o3"], env=env, expected=5,
        reason="requires the ARM64 baseline backend")
    run(binary, ["--validate-crate", "mylib"], env=env, expected=5,
        reason="proof driver did not record the validation inputs")
    print("Checked the build gate and eighteen refusals", flush=True)
    if inputs:
        manifest = dict(env, BROKEN_INPUTS=inputs.read_text())
        for crates, reason in [
                (["nonexistent"], "missing validation crate nonexistent"),
                (["mylib", "mylib"], "repeated validation crate"),
                (["app"], "unsupported body for app::main")]:
            run(binary, [a for c in crates for a in ("--validate-crate", c)],
                env=manifest, expected=5, reason=reason)
        print("Checked missing, repeated and unsupported libraries", flush=True)


def direct_call(work, out, pair=False):
    """The driver output must reach the selected call with unchanged arguments."""
    good = out.with_name(out.name + ".build") / "prove" / out.name
    if out.read_bytes() != good.read_bytes():
        raise ValueError("entry executable differs from proof driver output")
    stub = work / "replay-entry"
    stub.write_text(REPLAY)
    stub.chmod(0o700)
    env = dict(os.environ, DRIVER_OUTPUT=str(good), RATTLE_PROVE=str(stub))
    binary = work / ("pair replay" if pair else "entry replay")
    custom = work / ("pair proof" if pair else "entry proof")
    callee = "pair::diff8" if pair else "mylib::lower"
    name = "app::main" if pair else "driver::main"
    run(binary, ["--validate-entry", "--work", custom, "--validate-leaf", callee],
        env=env, expected=0, reason=f"Checked entry {name}",
        crates=out.parent / "crates" if pair else HERE / "entry.crates")
    report, = list(custom.glob("validation.*/proof/report.json"))
    record = json.loads(report.read_text())
    if (record["entry"]["name"] != name or record["entry"]["argument"] != (231 if pair else 172)
            or record["entry"].get("second") != (64 if pair else None)
            or record["entry"]["callee"] != callee or len(record["functions"]) != 1
            or record["functions"][0]["literal"] != (None if pair else 130)
            or not record["functions"][0]["minus"]
            or binary.read_bytes() != good.read_bytes()
            or subprocess.run([binary], timeout=10).returncode != (167 if pair else 42)):
        raise ValueError("entry report or return mismatch")
    print("Checked the direct call and the requested leaf together", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retained", type=Path, help="use the outputs of a previous build of this fixture")
    parser.add_argument("--retained-entry", type=Path, help="also exercise entry.crates outputs")
    parser.add_argument("--retained-pair", type=Path, help="also exercise the call-pair-diff fixture")
    parser.add_argument("--inputs", type=Path, help="manifest from a typed build for library refusal tests")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), args.retained, args.inputs)
        if args.retained_entry:
            direct_call(Path(tmp), args.retained_entry.resolve(strict=True))
        if args.retained_pair:
            direct_call(Path(tmp), args.retained_pair.resolve(strict=True), pair=True)
