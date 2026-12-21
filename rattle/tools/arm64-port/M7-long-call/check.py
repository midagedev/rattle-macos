# SPDX-License-Identifier: Apache-2.0
"""Check against the same slide model used in the native Mach-O fixture."""
import json
import re
import os
from pathlib import Path
import subprocess
import tempfile

here = Path(__file__).resolve().parent
steps = here.parent / "M7-steps"
config = json.loads((steps / "antt-project.json").read_text())
config["name"] = "LongCall"
config["mounts"]["A64Steps"] = "."
config["mounts"] = {k: str((steps / v).resolve()) for k, v in config["mounts"].items()}
with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    (folder / "antt-project.json").write_text(json.dumps(config))
    src = folder / "src"
    src.mkdir()
    (src/"Pages.antt").write_text((here.parent/"M7-pages/Lib.antt").read_text())
    body = (here/"Lib.antt").read_text()
    (folder / "caller.s").write_text("""
.text
.globl _main
_main:
 stp x29,x30,[sp,#-16]!
 adrp x16,_callee@PAGE
 add x16,x16,_callee@PAGEOFF
 blr x16
 add x0,x0,#1
 ldp x29,x30,[sp],#16
 ret
""")
    (folder / "target.s").write_text("""
.text
.space 4100
.globl _callee
_callee:
 mov x0,#41
 ret
""")
    subprocess.run(["clang", "-arch", "arm64", "-c", "caller.s"], cwd=folder, check=True)
    subprocess.run(["clang", "-arch", "arm64", "caller.o", "target.s", "-o", "p"], cwd=folder, check=True)

    def output(*args):
        return subprocess.check_output(args, cwd=folder, text=True)

    rel = output("otool", "-rv", "caller.o")
    if not re.search(r"^00000008 False\s+long\s+True\s+(?:PAGOF12|PAGEOFF12)\s+False\s+_callee\s+"
                     r"00000004 True\s+long\s+True\s+PAGE21\s+False\s+_callee$", rel, re.M):
        raise ValueError(rel)
    symbols = {name: int(addr, 16) for addr, name in re.findall(
        r"^([a-f0-9]+) T (_main|_callee)$", output("nm", "p"), re.M)}
    pc, dst = symbols["_main"] + 4, symbols["_callee"]

    def text(file):
        code = {}
        for line in output("otool", "-t", file).splitlines()[2:]:
            start, *words = line.split()
            for i, word in enumerate(words):
                code[int(start, 16) + 4*i] = int(word, 16)
        return code

    obj = text("caller.o")
    if (obj[4], obj[8], obj[12]) != (0x90000010, 0x91000210, 0xD63F0200):
        raise ValueError("unexpected placeholders or BLR")
    linked = text("p")
    if linked[dst + 4] != 0xD65F03C0:
        raise ValueError("expected RET X30")
    hi, lo, call = linked[pc], linked[pc+4], linked[pc+8]
    body += f"""
pub native-call : Long {pc} {dst} {hi} {lo} {call}
native-call = long-call {pc} {dst} {hi} {lo} (page-pair {pc} {dst} 16 omega omega omega)
"""
    path = src/"Lib.antt"
    path.write_text(body)
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", src]
    subprocess.run(cmd, check=True)
    if subprocess.run([folder / "p"], timeout=10).returncode != 42:
        raise ValueError("failed to return to the ADD after BLR")
    print("BLR returned 41 and caller added 1", flush=True)
    for old, new in [
        ("pc = s.pc + 8", "pc = s.pc + 4"),
        ("eqb r 16", "eqb r 17"),
        ("8589934592 *", "4294967296 *"),
        ("0xD61F0200", "0xD63F0200"),
    ]:
        if body.count(old) != 1:
            raise ValueError(old)
        path.write_text(body.replace(old, new))
        bad = subprocess.run(cmd, capture_output=True, text=True)
        if bad.returncode != 1 or "in `long-call`" not in bad.stdout + bad.stderr:
            raise ValueError((bad.stdout + bad.stderr)[:700])
        print("Rejected", new, flush=True)
