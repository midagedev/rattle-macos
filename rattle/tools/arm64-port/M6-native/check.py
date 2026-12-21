# SPDX-License-Identifier: Apache-2.0
"""Compile and run both modes. Check the linked selector exit in each object."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import sys

here = Path(__file__).resolve().parent
root = here.parents[2]
runtime = root / "compiler/backend/runtime/darwin"
compiler = Path(os.environ["RATTLE_BIN"]).resolve(strict=True)
sys.path.insert(0, str(here.parent / 'M7-writes'))
from measure import section
exit_bytes = bytes.fromhex("e60300aa bf030091 fd7bc1a8 c0035fd6")


def inspect(obj, mode):
    text = bytes(section(obj.read_bytes()))
    symbols = subprocess.check_output(["nm", "-n", obj], text=True)
    asm = subprocess.check_output(["otool", "-tvV", obj], text=True)
    selected = set()
    for name in ("combine", "chain", "narrow", "minimum", "gap", "nested", "repeat", "fallback"):
        # Mach-O can have both a signature record and a code label with this name.
        offsets = re.findall(r"^([0-9a-fA-F]+) [Tt] app::" + name + "$", symbols, re.M)
        entry, = [int(a, 16) for a in offsets if text.startswith(bytes.fromhex("fd7bbfa9"), int(a, 16))]
        if not re.search(r'\bbl\s+"?app::' + name + r'(?:\.thunk)?"?$', asm, re.M):
            raise ValueError(f"missing direct call to {name}")
        end = text.index(bytes.fromhex("c0035fd6"), entry, entry + 512) + 4
        if text[entry:end].endswith(exit_bytes):
            selected.add(name)
    expected = {"combine", "chain", "narrow", "minimum", "gap", "nested", "repeat"}
    if selected != (expected if mode == "native" else set()):
        raise ValueError((mode, selected))


def test(work, source, mode):
    obj = work / (mode + ".o")
    exe = work / mode
    flags = ["-O3", "--whole-program"] if mode == "native" else ["--baseline"]
    result = subprocess.run([compiler, "build", "--threads", "2", "--crate-name", "app",
                             "--output", obj, "--unproved", "--target", "aarch64-macos",
                             *flags, "--notes", "--library-crates", "core",
                             f"core={root}/library/core/src/lib.rt", f"app={source},core"],
                            capture_output=True, timeout=900)
    text = result.stderr.decode(errors="replace")
    print(text.strip(), flush=True)
    result.check_returncode()
    inspect(obj, mode)
    note = re.findall(r"native selection, (\d+) optimized machine functions", text)
    if note != (["7"] if mode == "native" else []):
        raise ValueError((mode, note))
    subprocess.run(["clang", "-arch", "arm64", obj, runtime/"shim.c", runtime/"threads.c",
                    "-o", exe], check=True)
    run = subprocess.run([exe], capture_output=True, timeout=30)
    return run.returncode, run.stdout, run.stderr


with tempfile.TemporaryDirectory() as temp:
    work = Path(temp)
    source = work / "app.rt"
    source.write_bytes((here/"../M6-abi/source.rt").read_bytes() + (here/"main.rt").read_bytes())
    native = test(work, source, "native")
    baseline = test(work, source, "baseline")
    if native != baseline or baseline[0] != 42:
        raise ValueError((native, baseline))
    print("Seven selected leaves and division fallback agree with baseline over 48 iterations.")
