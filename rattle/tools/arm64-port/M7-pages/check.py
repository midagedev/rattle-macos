# SPDX-License-Identifier: Apache-2.0
"""Check against the same slide model used in the native Mach-O fixture."""
import json
import re
import os
from pathlib import Path
import subprocess
import tempfile

from negative import checked_object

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
    def fixture(binary, instruction, padding, payload, placeholder, extra=0):
        suffix = f"{extra:+d}" if extra else ""
        (folder / "caller.s").write_text(
            f".text\n.globl _main\n_main:\n adrp x9,_payload@PAGE{suffix}\n"
            f" {instruction}\n ret\n")
        prefix = ".byte 42\n.space 11\n" if extra == -12 else ""
        (folder / "data.s").write_text(
            f".data\n.space {padding}\n{prefix}.globl _payload\n_payload:\n{payload}\n")
        original = folder / f"{binary}.o"
        subprocess.run(["clang", "-arch", "arm64", "-c", "caller.s", "-o", original], cwd=folder, check=True)
        field = extra & 0xffffff
        obj = checked_object(original, field) if extra < 0 else original.name
        subprocess.run(["clang", "-arch", "arm64", obj, "data.s", "-o", binary], cwd=folder, check=True)

        def output(*args):
            return subprocess.check_output(args, cwd=folder, text=True)

        rel = output("otool", "-rv", obj)
        if extra:
            for site in ("00000004", "00000000"):
                record = rf"^{site} False\s+long\s+False\s+ADDEND\s+False\s+addend = 0x{field:06x}\n(?={site} )"
                rel, count = re.subn(record, "", rel, flags=re.M)
                if count != 1:
                    raise ValueError(rel)
        if not re.search(r"^00000004 False\s+long\s+True\s+(?:PAGOF12|PAGEOFF12)\s+False\s+_payload\s+"
                         r"00000000 True\s+long\s+True\s+PAGE21\s+False\s+_payload$", rel, re.M):
            raise ValueError(rel)
        syms = {name: int(addr, 16) for addr, name in re.findall(
            r"^([a-f0-9]+) [TD] (_main|_payload)$", output("nm", binary), re.M)}
        pc, dst = syms["_main"], syms["_payload"]

        def pair(file, address):
            row = re.search(rf"^0*{address:x}\s+([a-f0-9]{{8}})\s+([a-f0-9]{{8}})\b",
                            output("otool", "-t", file), re.M)
            return tuple(int(word, 16) for word in row.groups())

        before = pair(obj, 0)
        if before != (0x90000009, placeholder):
            raise ValueError("unexpected relocation placeholders")
        hi, lo = pair(binary, pc)
        if dst % 4096 == 0 or dst // 4096 == pc // 4096:
            raise ValueError("fixture must exercise both immediates")
        return pc, dst, hi, lo, *before

    pc, dst, hi, lo, _, _ = fixture("p", "add x9,x9,_payload@PAGEOFF\n ldrb w0,[x9]", 4133, ".byte 42", 0x91000129)
    addr, data, page, load, _, _ = fixture("ldr", "ldr x0,[x9,_payload@PAGEOFF]\n lsr x0,x0,#56", 8184,
                                     ".quad 0x2a00000000000001", 0xF9400120)
    if data % 4096 != 4088:
        raise ValueError("expected last aligned slot on the page")
    site, sym, high, low, a, b = fixture("carry", "add x9,x9,_payload@PAGEOFF+12\n ldrb w0,[x9]",
                                        4092, ".space 12\n.byte 42", 0x91000129, 12)
    if sym % 4096 != 4092:
        raise ValueError("expected a carry across the page boundary")
    point, symbol, h, l, x, y = fixture("borrow", "add x9,x9,_payload@PAGEOFF-12\n ldrb w0,[x9]",
                                         4092, ".byte 0", 0x91000129, -12)
    if symbol % 4096 != 8:
        raise ValueError("expected a borrow across the page boundary")
    # Independent unmodified Apple assembly. Place a real label at symbol-12.
    oracle, target, oh, ol, _, _ = fixture(
        "oracle", "add x9,x9,_payload@PAGEOFF\n ldrb w0,[x9]", 4092,
        ".byte 42\n.space 11\n.globl _anchor\n_anchor:\n.byte 0", 0x91000129)
    symbols = subprocess.check_output(["nm", folder / "oracle"], text=True)
    anchor, = re.findall(r"^([a-f0-9]+) D _anchor$", symbols, re.M)
    if int(anchor, 16) != target + 12 or (oracle, target, oh, ol) != (point, symbol - 12, h, l):
        raise ValueError("negative relocation disagrees with unmodified label fixture")
    body = (here / "Lib.antt").read_text() + f"""
pub native-pair : Pair {pc} {dst} 9 {hi} {lo}
native-pair = page-pair {pc} {dst} 9 omega omega omega

pub native-load : LoadPair {addr} {data} 9 0 {page} {load}
native-load = load-pair {addr} {data} 9 0 omega omega omega omega omega

pub native-carry : Pair {site} ({sym} + 12) 9 {high} {low} ×
    ((slide : ℕ) → slide % 4096 ≡ 0 →
        decoded ({site} + slide) {high} {low} ≡ {sym} + 12 + slide)
native-carry = relocated {site} {sym} 12 9 {a} {b} {high} {low}
    omega omega omega omega omega omega omega omega

pub native-borrow : Pair {point} ({symbol} - 12) 9 {h} {l} ×
    ((slide : ℕ) → slide % 4096 ≡ 0 →
        decoded ({point} + slide) {h} {l} + 16777216 ≡ {symbol} + 16777204 + slide)
native-borrow = negative-pair {point} {symbol} 16777204 9 {x} {y} {h} {l}
    omega omega omega omega omega omega omega omega omega omega
"""
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", src]
    path = src / "Lib.antt"
    path.write_text(body)
    subprocess.run(cmd, check=True)
    if subprocess.run([folder / "p"], timeout=10).returncode != 42:
        raise ValueError("failed to read payload")
    print("Linked PAGE21 and PAGEOFF12 returned 42", flush=True)
    if subprocess.run([folder / "ldr"], timeout=10).returncode != 42:
        raise ValueError("failed to load the high byte of the 64-bit payload")
    print("Scaled LDR at byte 4088 returned 42", flush=True)
    if subprocess.run([folder / "carry"], timeout=10).returncode != 42:
        raise ValueError("failed to carry ADDEND into the next page")
    print("Paired ADDENDs crossed the page boundary and returned 42", flush=True)
    if subprocess.run([folder / "borrow"], timeout=10).returncode != 42:
        raise ValueError("failed to borrow into the previous page")
    print("Negative ADDENDs reached the previous page and returned 42", flush=True)
    if subprocess.run([folder / "oracle"], timeout=10).returncode != 42:
        raise ValueError("unmodified alternate-label fixture failed")
    print("Unmodified direct-label fixture matched both linked words and returned 42", flush=True)
    for theorem, old, new in [
        ("negative-exact", "sym - (16777216 - field)", "sym + (16777216 - field)"),
        ("negative-exact", "16777216 - field ≤ sym →", "16777216 - field ≤ sym + 1 →"),
        ("negative-pair", "patch-low b (reduce-symbol sym field) 0", "patch-low b sym 0"),
        ("relocated", "let i = delta pc (sym + extra)", "let i = delta pc sym"),
        ("relocated", "1024 * ((sym + extra) % 4096)", "1024 * (sym % 4096)"),
        ("relocated", "- 8589934592 *", "- 4294967296 *"),
        ("page-pair", "dst / 4096 - pc / 4096", "dst / 4096 - (pc + 4) / 4096"),
        ("page-pair", "32 * d + d", "32 * d + 1"),
        ("page-pair", "1024 * (dst % 4096)", "1024 * (dst % 2048)"),
        ("page-pair", "slide % 4096 ≡ 0 →", "slide % 2048 ≡ 0 →"),
        ("load-pair", "(dst % 4096) / 8", "(dst % 4096) / 4"),
        ("load-pair", "dst % 8 ≡ 0", "dst % 4 ≡ 0"),
        ("load-pair", "32 * n + t", "32 * t + n"),
    ]:
        if old not in body:
            raise ValueError(old)
        path.write_text(body.replace(old, new, 1))
        bad = subprocess.run(cmd, capture_output=True, text=True)
        if bad.returncode != 1 or f"in `{theorem}`" not in bad.stdout + bad.stderr:
            raise ValueError((bad.stdout + bad.stderr)[:700])
        print("Rejected", new, flush=True)
