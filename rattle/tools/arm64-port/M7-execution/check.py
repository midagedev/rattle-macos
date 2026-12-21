# SPDX-License-Identifier: Apache-2.0
"""Run one decoded baseline call from its Mach-O bytes inside AnTT."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
mir = here.parent/"M7-mir-step"
steps = here.parent/"M7-steps"
sys.path[:0] = [str(mir), str(here.parent/"M7-writes")]
from boundary import Reader, verify
from measure import section
layout_dir = here.parent / "M7-layout"
sys.path.insert(0, str(layout_dir))
from macho_facts import facts, trace_words

if len(sys.argv) != 2:
    raise SystemExit("usage: check.py M7_PATH_DIRECTORY")
work = Path(sys.argv[1])
exe = work/"p"
caller, callee = verify(work/"mylib.mir", work/"p.build/prove/p.mir")
text = section(exe.read_bytes())
layout = subprocess.check_output(["otool", "-l", exe], text=True)
base = int(re.search(r"sectname __text\s+segname __TEXT\s+addr (0x\w+)", layout)[1], 16)
verdict = (work/"p.build/prove/p.mir").read_bytes()
reader = Reader(verdict)
reader.take(12)
if reader.count() != 15:
    raise ValueError("review verdict unit count")
prefix_items = {}
unit_offsets = []
for _ in range(8):
    unit_offsets.append(reader.pos)
    reader.unit(prefix_items)
end = reader.pos
image = {"caller": caller, "callee": callee, "envelope": verdict[:end]}
for field, pc, size in [("child", 0x100004010, 68), ("parent", 0x100004070, 60),
                        ("overflow", 0x1000041A0, 4)]:
    if not base <= pc <= base + len(text) - size:
        raise ValueError(field)
    image[field] = text[pc-base:pc-base+size]

expected, trace = trace_words(exe)
if not trace or len(expected) != 33:
    raise ValueError("expected all 33 words of the linked call")
layout_src = (layout_dir/"Lib.antt").read_text() + "\n" + facts(exe.read_bytes(), expected, None) + "\n"
config = json.loads((steps/"antt-project.json").read_text())
config["name"] = "MirStep"
config["mounts"]["A64Steps"] = "."
config["mounts"] = {k: str((steps/v).resolve()) for k, v in config["mounts"].items()}
imports = """pub mod Loaded
from MirStep.Loaded use read-image, text-end, """ + ", ".join(f"fetch-{i}" for i in range(len(expected))) + """
pub mod Flags
from MirStep.Flags use ge, compare
from native.Bool use leb
from native.List use get_or
from RattleLemmas.Widths use w8, w32
from std.Path use subst⁻¹, ap, ◌∙◌
from Prim.Native.Nat use ◌≤◌
from Prim.Native.Nat use ◌*◌, ◌/◌, ◌%◌, ◌-◌, ◌^◌
from A64Steps use target26
"""
payload = imports + (mir/"Payload.antt").read_text()
machine = "\n".join((here/name).read_text() for name in ("Run.antt", "Slide.antt", "Leaf.antt", "Stack.antt", "Envelope.antt"))
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    (root/"antt-project.json").write_text(json.dumps(config))
    src = root/"src"
    src.mkdir()
    (src/"Loaded.antt").write_text(layout_src)
    shutil.copyfile(mir/"Lib.antt", src/"Increment.antt")
    shutil.copyfile(here.parent/"M7-flags/src/Lib.antt", src/"Flags.antt")
    inputs = "".join(f"\nabbrev pub {k} : List ℕ\n{k} = [ {', '.join(map(str,v))} ]\n" for k,v in image.items())
    (src/"Lib.antt").write_text(payload + inputs + machine)
    cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-cache", src]
    subprocess.run(cmd, check=True, timeout=180)
    for theorem, before, after in [
        ("leaf-mir", "x % 256 < 255 →", "x % 256 < 256 →"),
        ("leaf-return", "k + 112 ≤ s →", "k + 111 ≤ s →"),
        ("leaf-return", "cpu l s f l x (x % 256 + 1)", "cpu l s f l x (x + 1)"),
        ("leaf-trap", "s < k + 112 →", "s < k + 113 →"),
    ]:
        prefix, spec = machine.split("pub " + theorem + " :", 1)
        altered = spec.replace(before, after, 1)
        if altered == spec:
            raise ValueError(before)
        (src/"Lib.antt").write_text(payload + inputs + prefix + "pub " + theorem + " :" + altered)
        bad = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
        if bad.returncode != 1 or f"in `{theorem}`" not in bad.stdout:
            raise ValueError(f"{theorem}: {bad.stdout[:600]}")
        print("Rejected", after, "in", theorem, flush=True)
    # Copy the eighth function ID over the first declaration's ID. Both
    # selected bodies and the direct call operand are left intact.
    duplicate = bytearray(image["envelope"])
    decl, func = unit_offsets[5] + 2, unit_offsets[7] + 1
    duplicate[decl:decl+8] = duplicate[func:func+8]
    # Keep the MIR and machine model fixed when corrupting a linked word.
    for name, field, offset, bit, theorem in [
        ("duplicate callee ID", "envelope", decl, None, "entry-matches"),
        ("change the verdict limits", "envelope", 0, 1, "entry-matches"),
        ("change the entry point", "envelope", 4, 1, "entry-matches"),
        ("change the caller length", "envelope", 32, 1, "entry-matches"),
        ("change the call target", "envelope", 66, 1, "entry-matches"),
        ("change an intervening unit count", "envelope", 95, 1, "entry-matches"),
        ("change the callee ID", "envelope", 907, 1, "entry-matches"),
        ("move both parent spill accesses", "parent", 40, None, "footprint"),
        ("wrong call destination", "parent", 32, 1, "agreement"),
        ("wrong argument", "parent", 28, 32, "agreement"),
        ("reload the wrong spill", "child", 51, 0, "agreement"),
        ("missing restore", "child", 60, 1, "agreement"),
        ("wrong return register", "parent", 56, 32, "agreement"),
        ("broken overflow branch", "child", 20, 1, "guards"),
        ("unknown trap", "overflow", 0, 1, "guards"),
        ("changed verdict", "caller", 47, 1, "agreement"),
    ]:
        original = image[field]
        altered = bytearray(original)
        if field == "envelope" and bit is None:
            altered = duplicate
        elif bit is None:
            # Reuse the child's STUR/LDUR pair at -32. The result is still 42.
            altered[offset:offset+8] = image["child"][48:56]
        elif bit:
            altered[offset] ^= bit
        else:
            # Replace LDUR X6,[X29,#-32] with LDUR X6,[X29,#-24].
            altered[48:52] = original[40:44]
        old = f"{field} = [ {', '.join(map(str, original))} ]"
        new = f"{field} = [ {', '.join(map(str, altered))} ]"
        if old == new or inputs.count(old) != 1:
            raise ValueError(name)
        # Check the targeted theorem before the general guard proofs. A broken
        # PC can make elaborating unrelated symbolic execution paths expensive.
        prefix = machine if field == "envelope" else machine.split("abbrev pub parent-check", 1)[0]
        (src/"Lib.antt").write_text(payload + inputs.replace(old, new) + prefix)
        bad = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
        if bad.returncode != 1 or f"in `{theorem}`" not in bad.stdout:
            raise ValueError(f"{name}: {bad.stdout[:600]}")
        if theorem == "footprint" and any(f"in `{other}`" in bad.stdout
                                            for other in ("agreement", "preserved", "guards")):
            raise ValueError("spill move also changed control flow or the result")
        print("Rejected", name, flush=True)
    for theorem, before, after in [
        ("first-guard", "fetch-17 z space", "fetch-18 z space"),
        ("outer-trap", "fetch-22 z space", "fetch-23 z space"),
        ("enter-call", "let ret : lr ≡ 0x100004094 + z", "let ret : lr ≡ 0x100004094"),
        ("finish", "0x100004098, 0x10000409C ]", "0x100004098, 0x1000040A0 ]"),
        ("slid-call", "0x10000404c, 0x100004050, 0x100004094,", "0x10000404c, 0x100004050, 0x100004098,"),
        ("slid-return", "3992 (0x100004094 + z)", "3992 0x100004094"),
        ("slid-traps", "0x10000401C, 0x100004020, 0x100004024, 0x1000041A0 ]", "0x10000401C, 0x100004020, 0x100004024, 0x1000041A4 ]"),
    ]:
        if machine.count(before) != 1:
            raise ValueError(before)
        (src/"Lib.antt").write_text(payload + inputs + machine.replace(before, after))
        bad = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
        if bad.returncode != 1 or f"in `{theorem}`" not in bad.stdout:
            raise ValueError(f"{theorem}: {bad.stdout[:600]}")
        print("Rejected wrong address in", theorem, flush=True)
    # The saved LR at SP - 8 may differ from the initial word on all three paths.
    for theorem, before, after in [
        ("caller-frame", "s ≤ x →", "s - 8 ≤ x →"),
        ("inner-frame", "s ≤ x →", "s - 8 ≤ x →"),
        ("outer-frame", "s ≤ x →", "s - 8 ≤ x →"),
        ("caller-below", "x + 144 < s", "x + 144 ≤ s"),
        ("inner-below", "x + 112 < s", "x + 112 ≤ s"),
        ("outer-below", "x + 16 < s", "x + 16 ≤ s"),
    ]:
        start = machine.index("pub " + theorem + " :")
        prefix, spec = machine[:start], machine[start:]
        altered = spec.replace(before, after, 1)
        if altered == spec:
            raise ValueError(theorem)
        (src/"Lib.antt").write_text(payload + inputs + prefix + altered)
        bad = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
        if bad.returncode != 1 or f"in `{theorem}`" not in bad.stdout:
            raise ValueError(f"{theorem}: {bad.stdout[:600]}")
        print("Rejected saved word as untouched in", theorem, flush=True)
    # Crossing a guard by one byte must invalidate the corresponding proof.
    for theorem, before, after in [
        ("linked-return", "k + 208 ≤ s →\n    run-at", "k + 207 ≤ s →\n    run-at"),
        ("inner-trap", "k + 96 ≤ s → s < k + 208", "k + 96 ≤ s → s < k + 209"),
        ("outer-trap", "k ≤ s → s < k + 96", "k ≤ s → s < k + 97"),
        ("enough", "k ≤ 3888", "k ≤ 3889"),
        ("parent-short", "4000 < k", "3999 < k"),
        ("child-short", "3888 < k", "3887 < k"),
    ]:
        if machine.count(before) != 1:
            raise ValueError(before)
        (src/"Lib.antt").write_text(payload + inputs + machine.replace(before, after))
        bad = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
        if bad.returncode != 1 or f"in `{theorem}`" not in bad.stdout:
            raise ValueError(f"{theorem}: {bad.stdout[:600]}")
        print("Rejected off-by-one limit in", theorem, flush=True)
