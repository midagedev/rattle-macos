# SPDX-License-Identifier: Apache-2.0
"""Compile and run both modes. Check the linked selector exit in each object."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import oracle

here = Path(__file__).resolve().parent
root = here.parents[2]
runtime = root / "compiler/backend/runtime/darwin"
compiler = Path(os.environ["RATTLE_BIN"]).resolve(strict=True)
sys.path.insert(0, str(here.parent / 'M7-writes'))
from measure import section

exit_bytes = bytes.fromhex("e60300aa bf030091 fd7bc1a8 c0035fd6")
signed_exit = bytes.fromhex("067c4093 bf030091 fd7bc1a8 c0035fd6")
selected_names = {"combine", "chain", "narrow", "minimum", "gap", "nested", "repeat"}
selected_names.update(name for name, _, _, _, selected in oracle.cases if selected)
signed_names = {name for name, _, result, _, selected in oracle.cases if selected and result == "i32"}
fallback_names = {"fallback"} | {name for name, _, _, _, selected in oracle.cases if not selected}


def inspect(obj, mode):
    text = bytes(section(obj.read_bytes()))
    symbols = subprocess.check_output(["nm", "-n", obj], text=True)
    asm = subprocess.check_output(["otool", "-tvV", obj], text=True)
    selected = set()
    for name in sorted(selected_names | fallback_names):
        # Mach-O can have both a signature record and a code label with this name.
        offsets = re.findall(r"^([0-9a-fA-F]+) [Tt] app::" + name + "$", symbols, re.M)
        entry, = [int(a, 16) for a in offsets if text.startswith(bytes.fromhex("fd7bbfa9"), int(a, 16))]
        if not re.search(r'\bbl\s+"?app::' + name + r'(?:\.thunk)?"?$', asm, re.M):
            raise ValueError(f"missing direct call to {name}")
        end = text.index(bytes.fromhex("c0035fd6"), entry, entry + 512) + 4
        body = text[entry:end]
        if body.endswith((exit_bytes, signed_exit)):
            if body.endswith(signed_exit) != (name in signed_names):
                raise ValueError(f"incorrect signed transfer for {name}")
            selected.add(name)
    expected = selected_names if mode == "native" else set()
    if selected != expected:
        raise ValueError((mode, "missing", expected - selected, "unexpected", selected - expected))


def test(work, source, mode):
    obj = work / (mode + ".o")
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
    if note != ([str(len(selected_names))] if mode == "native" else []):
        raise ValueError((mode, note))
    return link_and_run(obj)


def link_and_run(obj):
    exe = obj.with_suffix("")
    subprocess.run(["clang", "-arch", "arm64", obj, runtime/"shim.c", runtime/"threads.c",
                    "-o", exe], check=True)
    run = subprocess.run([exe], capture_output=True, timeout=30)
    return run.returncode, run.stdout, run.stderr


def sixth_mutation(work, checks):
    # Make the six-input leaf read its fifth argument twice. The first
    # call uses 69 and 86, so losing the last input must change its OR.
    obj = work / "native.o"
    data = bytearray(obj.read_bytes())
    code = section(data)
    asm = subprocess.check_output(["otool", "-tvV", obj], text=True)
    body, = re.findall(r"^app::six:\n((?:[0-9a-fA-F]+\s+[^\n]*\n)+)", asm, re.M)
    site, = re.findall(r"^([0-9a-fA-F]+)\s+orr\s+x\d+, x4, x5$", body, re.M)
    offset = int(site, 16)
    word = int.from_bytes(code[offset:offset+4], "little")
    if word & ~31 != 0xaa050080:
        raise ValueError("unexpected sixth argument encoding")
    code[offset:offset+4] = (word ^ (1 << 16)).to_bytes(4, "little")
    broken = work / "lost-sixth.o"
    broken.write_bytes(data)
    expected = int(re.findall(r"if six\(.*?return (\d+);", checks)[0])
    if link_and_run(broken) != (expected, b"", b""):
        raise ValueError("sixth argument substitution went undetected")


def signed_mutation(work, checks):
    # The baseline caller also sign extends X6. NOP that redundant extension
    # in a disposable object so a zero-extended return cannot hide behind it.
    obj = work / "native.o"
    asm = subprocess.check_output(["otool", "-tvV", obj], text=True)
    calls = re.findall(r'^([a-fA-F0-9]+)\s+bl\s+"?app::invert_signed(?:\.thunk)?"?$', asm, re.M)
    data = bytearray(obj.read_bytes())
    code = section(data)
    if len(calls) != checks.count("invert_signed("):
        raise ValueError("missing signed call sites")
    for site in calls:
        pos = int(site, 16) + 4
        if code[pos:pos + 4] != bytes.fromhex("c67c4093"):
            raise ValueError("expected SXTW X6, W6 after BL")
        code[pos:pos + 4] = bytes.fromhex("1f2003d5")
    direct = work / "direct.o"
    direct.write_bytes(data)
    if link_and_run(direct) != (42, b"", b""):
        raise ValueError("raw X6 disagrees with rustc")
    # MOV W6, W0 clears high bits. The second invert_signed call returns i32::MIN.
    broken = work / "zero.o"
    if bytes(code).count(signed_exit) != len(signed_names):
        raise ValueError("unexpected number of signed i32 exits")
    code[:] = bytes(code).replace(signed_exit, bytes.fromhex("e603002a") + signed_exit[4:])
    broken.write_bytes(data)
    expected, = re.findall(r"invert_signed\(i32::MAX\).*return (\d+);", checks)
    if link_and_run(broken) != (int(expected), b"", b""):
        raise ValueError("unexpected zero-extension mutation outcome")


with tempfile.TemporaryDirectory() as temp:
    work = Path(temp)
    source = work / "app.rt"
    shared, checks = oracle.generate(work)
    main = (here/"main.rt").read_text().replace("    42\n", checks + "\n    42\n")
    source.write_text((here/"../M6-abi/source.rt").read_text() + shared + "\n" + main)
    native = test(work, source, "native")
    baseline = test(work, source, "baseline")
    if native != baseline or baseline[0] != 42:
        raise ValueError((native, baseline))
    signed_mutation(work, checks)
    sixth_mutation(work, checks)
    if path := os.environ.get("M6_NATIVE_OBJECT"):
        with Path(path).open("xb") as saved:
            saved.write((work / "native.o").read_bytes())
    print(f"{len(selected_names)} native leaves, {len(fallback_names)} fallbacks, "
          f"48 loop iterations and {len(checks.splitlines())} rustc comparisons passed.")
