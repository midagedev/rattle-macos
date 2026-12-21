# SPDX-License-Identifier: Apache-2.0
"""Compare opt-in whole-program MIR optimization with native ARM64 baseline."""
import os
from pathlib import Path
import subprocess
import tempfile

here = Path(__file__).resolve().parent
root = here.parents[2]
rt = root / "compiler/backend/runtime/darwin"
binary = Path(os.environ["RATTLE_BIN"]).resolve(strict=True)
target = ["--target", "aarch64-macos"]
o3 = ["-O3", "--whole-program"]


def invoke(step, flags, output, inputs):
    command = [binary, step, "--threads", "2", "--crate-name", "app", "--output", output]
    if step == "build":
        command.append("--unproved")
    return subprocess.run(command + flags + inputs, stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=900)


def reject(step, flags, output):
    result = invoke(step, flags, output, ["no-input"])
    if (result.returncode <= 0 or b"native -O3 is unavailable" not in result.stderr
            or output.exists()):
        raise ValueError(f"unexpected {step} result {result.returncode}: {result.stderr!r}")


def build(source, flags, out):
    obj = out.with_suffix(".o")
    inputs = ["--library-crates", "core", f"core={root}/library/core/src/lib.rt", f"app={source},core"]
    result = invoke("build", flags + ["--notes"], obj, inputs)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace"))
    if "-O3" in flags and b"experimental ARM64 O3 MIR:" not in result.stderr:
        raise ValueError("missing optimizer report")
    print(result.stderr.decode(errors="replace").strip(), flush=True)
    if obj.read_bytes()[:8] != bytes.fromhex("cffaedfe0c000001"):
        raise ValueError("expected little-endian ARM64 Mach-O")
    symbols = subprocess.check_output(["nm", "-gUj", obj]).splitlines()
    if b"_main" not in symbols:
        raise ValueError("no _main")
    subprocess.run(["clang", "-arch", "arm64", obj, rt/"shim.c", rt/"threads.c", "-o", out],
                   check=True)
    run = subprocess.run([out], capture_output=True, timeout=30)
    return run.returncode, run.stdout, run.stderr


with tempfile.TemporaryDirectory() as temp:
    work = Path(temp)
    for step in ["build", "object", "verdict"]:
        reject(step, target + ["-O3"], work/"refused")
        reject(step, o3 + target + ["--no-fallback"], work/"refused")
        if step != "build":
            reject(step, target + o3, work/"refused")
    print("Rejected unsupported scopes, output modes and forced native selection", flush=True)
    for index, source in enumerate([here.parent/"M5-quick/constant.rt", here.parent/"M6/product-test.rt"]):
        flags = target + o3 if index else o3 + target
        optimized = build(source, flags, work/f"mir{index}")
        baseline = build(source, target + ["--baseline"], work/f"base{index}")
        if baseline[0] != 42 or optimized != baseline:
            raise ValueError((source, optimized, baseline))
        print(f"{source.name}: baseline and optimized MIR returned 42 with identical output", flush=True)
