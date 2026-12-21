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
config["name"] = "PagePair"
config["mounts"] = {k: str((steps / v).resolve()) for k, v in config["mounts"].items()}
with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    (folder / "antt-project.json").write_text(json.dumps(config))
    src = folder / "src"
    src.mkdir()
    (folder / "caller.s").write_text(
        ".text\n.globl _main\n_main:\n adrp x9,_payload@PAGE\n"
        " add x9,x9,_payload@PAGEOFF\n ldrb w0,[x9]\n ret\n")
    (folder / "data.s").write_text(
        ".data\n.space 4133\n.globl _payload\n_payload:\n.byte 42\n")
    subprocess.run(["clang", "-arch", "arm64", "-c", "caller.s"], cwd=folder, check=True)
    subprocess.run(["clang", "-arch", "arm64", "caller.o", "data.s", "-o", "p"], cwd=folder, check=True)

    def output(*args):
        return subprocess.check_output(args, cwd=folder, text=True)

    rel = output("otool", "-rv", "caller.o")
    if not re.search(r"^00000004 False\s+long\s+True\s+(?:PAGOF12|PAGEOFF12)\s+False\s+_payload\s+"
                     r"00000000 True\s+long\s+True\s+PAGE21\s+False\s+_payload$", rel, re.M):
        raise ValueError(rel)
    syms = {name: int(addr, 16) for addr, name in re.findall(
        r"^([a-f0-9]+) [TD] (_main|_payload)$", output("nm", "p"), re.M)}
    pc, dst = syms["_main"], syms["_payload"]

    def pair(file, address):
        row = re.search(rf"^0*{address:x}\s+([a-f0-9]{{8}})\s+([a-f0-9]{{8}})\b",
                        output("otool", "-t", file), re.M)
        return tuple(int(word, 16) for word in row.groups())

    if pair("caller.o", 0) != (0x90000009, 0x91000129):
        raise ValueError("unexpected relocation placeholders")
    hi, lo = pair("p", pc)
    if dst % 4096 == 0 or dst // 4096 == pc // 4096:
        raise ValueError("fixture must exercise both immediates")
    body = (here / "Lib.antt").read_text() + f"""
pub native-pair : Pair {pc} {dst} 9 {hi} {lo}
native-pair = page-pair {pc} {dst} 9 omega omega omega
"""
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", src]
    path = src / "Lib.antt"
    path.write_text(body)
    subprocess.run(cmd, check=True)
    if subprocess.run([folder / "p"], timeout=10).returncode != 42:
        raise ValueError("failed to read payload")
    print("Linked PAGE21 and PAGEOFF12 returned 42", flush=True)
    for old, new in [
        ("dst / 4096 - pc / 4096", "dst / 4096 - (pc + 4) / 4096"),
        ("32 * d + d", "32 * d + 1"),
        ("1024 * (dst % 4096)", "1024 * (dst % 2048)"),
        ("slide % 4096", "slide % 2048"),
    ]:
        if body.count(old) != 1:
            raise ValueError(old)
        path.write_text(body.replace(old, new))
        bad = subprocess.run(cmd, capture_output=True, text=True)
        if bad.returncode != 1 or "in `page-pair`" not in bad.stdout + bad.stderr:
            raise ValueError((bad.stdout + bad.stderr)[:700])
        print("Rejected", new, flush=True)
