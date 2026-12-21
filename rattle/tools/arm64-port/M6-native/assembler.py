# SPDX-License-Identifier: Apache-2.0
"""Diagnostics for the real 17-crate assembler workload."""
from collections import Counter
from pathlib import Path
import re
import shutil
import subprocess

from measure import section


def keep_encoders(lines, work):
    """Change only the inlining annotations on five unmodified encoder bodies."""
    index, = [i for i, row in enumerate(lines) if row.startswith("arm64_encode ")]
    name, source, *deps = lines[index].split()
    copy = work / "arm64_encode"
    shutil.copytree(Path(source).parent, copy)
    for file, names in [("lib.rt", ["field", "reg"]), ("imm.rt", ["ones", "low", "half"])]:
        path = copy / file
        text = path.read_text()
        for fn in names:
            attrs = "#[inline(always)]\n" if file == "lib.rt" else ""
            marker = f"pub fn {fn}("
            if text.count(attrs + marker) != 1:
                raise ValueError(f"unexpected declaration of {fn}")
            text = text.replace(attrs + marker, "#[inline(never)]\n" + marker)
        path.write_text(text)
    lines[index] = " ".join([name, str(copy / "lib.rt"), *deps])


def diagnostics(notes, count):
    rows = re.findall(r"^native-arm64 ([\w-]+) (.*)$", notes, re.M)
    if not rows:
        print("This compiler does not report per-function selection decisions.")
        return []
    total, = re.findall(r"O3 declined \d+ of (\d+) functions", notes)
    if len(rows) != int(total) or sum(kind == "selected" for kind, _ in rows) != count:
        raise ValueError("incomplete native selector trace")
    kinds = {n: k for k, n in rows}
    local = {}
    for line in notes.splitlines():
        if not line.startswith("native-local "):
            continue
        match = re.fullmatch(r"native-local (pair|(?:forward|indexed) ([1-9][0-9]*)) (.+)", line)
        if not match:
            raise ValueError(line)
        name = match[3]
        operation = match[1].split()[0]
        sites = local.setdefault(name, {})
        if operation in sites or name not in kinds:
            raise ValueError(("inconsistent local rewrite", name))
        sites[operation] = int(match[2] or "1")
    if local:
        if len(kinds) != len(rows) or any(kinds[n] in ("selected", "missing", "data") for n in local):
            raise ValueError("ambiguous local rewrite owner")
        print("Local rewrites in", len(local), "other functions,",
              sum(v.get("pair", 0) for v in local.values()), "pairs and",
              sum(v.get("forward", 0) for v in local.values()), "adjacent and",
              sum(v.get("indexed", 0) for v in local.values()), "indexed loads", flush=True)
    for prefix in ["", "assembler::", "arm64_encode::"]:
        reasons = Counter(kind for kind, name in rows if name.startswith(prefix))
        print(prefix or "all", dict(reasons), flush=True)
    return [name for kind, name in rows if kind == "selected"]


def check_encoders(obj, names, work, runtime):
    """Check calls and return convention, then deliberately corrupt one result."""
    data = bytearray(obj.read_bytes())
    code = section(data)
    symbols = subprocess.check_output(["nm", "-n", obj], text=True)
    asm = subprocess.check_output(["otool", "-tvV", obj], text=True)
    exit_bytes = bytes.fromhex("e60300aa bf030091 fd7bc1a8 c0035fd6")
    expected = {"arm64_encode::reg", "arm64_encode::field", "arm64_encode::imm::ones",
                "arm64_encode::imm::low", "arm64_encode::imm::half"}
    if not expected <= set(names):
        raise ValueError(f"unselected encoders {expected - set(names)}")
    for name in sorted(expected):
        label = re.escape(name)
        offsets = re.findall(r"^([0-9a-fA-F]+) [Tt] " + label + "$", symbols, re.M)
        entry, = [int(addr, 16) for addr in offsets
                  if code[int(addr, 16):int(addr, 16) + 4] == bytes.fromhex("fd7bbfa9")]
        calls = re.findall(r'\bbl\s+"?' + label + r'(?:\.thunk)?"?$', asm, re.M)
        if not calls:
            raise ValueError(f"missing direct call to {name}")
        body = bytes(code[entry:entry + 512])
        end = body.index(bytes.fromhex("c0035fd6")) + 4
        if not body[:end].endswith(exit_bytes):
            raise ValueError(f"missing X6 return from {name}")
        print(name, len(calls), "call sites", flush=True)
        if name == "arm64_encode::reg":
            # MOV X6, XZR forces register fields to zero.
            code[entry + end - 16:entry + end - 12] = bytes.fromhex("e6031faa")
    broken = work / "broken.o"
    broken.write_bytes(data)
    subprocess.run(["cc", "-arch", "arm64", broken, runtime/"shim.c", runtime/"threads.c",
                    "-o", work/"broken"], check=True)
    run = subprocess.run([work/"broken"], capture_output=True, timeout=30)
    if run.returncode != 2:
        raise ValueError(f"expected incorrect address or RET encoding, got {run.returncode}")
    print("Rejected zero register-field mutation", flush=True)
