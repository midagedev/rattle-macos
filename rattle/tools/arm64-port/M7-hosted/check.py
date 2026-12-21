#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the linked M6-object-ffi shared imports with the concrete leaf invoke."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "M6-object-ffi"))
import transitive


def image(path):
    names = {}
    for line in subprocess.check_output(["nm", "-n", path], text=True).splitlines():
        fields = line.split()
        if len(fields) == 3 and fields[1] in ("t", "T"):
            names[fields[2]] = int(fields[0], 16)
    text = {}
    for line in subprocess.check_output(["otool", "-t", path], text=True).splitlines():
        fields = line.split()
        if fields and re.fullmatch("[a-f0-9]{16}", fields[0]):
            for i, word in enumerate(fields[1:]):
                text[int(fields[0], 16) + 4*i] = int(word, 16)
    return names, text


def inspect(path, active, dead):
    names, text = image(path)
    if f"helper::{dead}::invoke::adapter" in names:
        raise ValueError("unused adapter survived")
    pc = names[f"helper::{active}::invoke::adapter"]
    return pc, names["_invoke"], names["_overflow"], text


def decode(pc, invoke, overflow, text):
    if pc % 4 or not 0 <= pc < invoke < 2**64-8:
        raise ValueError("addresses")
    at = pc
    stores = []

    def take(word):
        nonlocal at
        if text[at] != word:
            raise ValueError(f"{at:x}: expected {word:08x}, got {text[at]:08x}")
        at += 4

    def spill(reg, source):
        word = text[at]
        offset = (word >> 10 & 4095)*8
        take(0xf90003e0 | offset//8 << 10 | reg)
        if offset + 8 > 160:
            raise ValueError("spill outside scratch area")
        stores.append((32 + offset, source))

    take(0xd10283ff)  # sub sp, sp, #160
    for r in (*range(9), 19):
        spill(r, f"(x {r})")
    for r in range(8):
        take(0x9e660006 | r << 5)  # fmov x6, dN
        spill(6, f"(d {r})")
    take(0x910283e7)  # x7 = incoming SP
    take(0xa9bf7bfd)
    stores.extend([(16, "(x 29)"), (24, "(x 30)")])
    for word in (0x910003fd, 0x928001e6, 0xab1d00c6, 0xf27cecc6,
                 0xeb1b00df, 0x5400004a):
        take(word)
    if not at < overflow < min(at + 2**27, 2**64) or (overflow-at) % 4:
        raise ValueError("overflow branch range")
    take(0x14000000 | (overflow-at)//4)
    take(0x910000df)
    take(0xf85700e0)  # ldur x0, [x7, #-144]
    if not at < invoke or (invoke-at) % 4 or invoke-at >= 2**27:
        raise ValueError("BL range")
    bl = at
    take(0x94000000 | (invoke-at)//4)
    if (text[invoke], text[invoke+4]) != (0xd37ff800, 0xd65f03c0):
        raise ValueError("expected lsl x0, x0, #1; ret")
    for word in (0x9102c3a7, 0xf90003e0, 0xf94003e6, 0xf85f80f3,
                 0x910003bf, 0xa8c17bfd, 0x910283ff, 0xd65f03c0):
        take(word)
    return stores, bl, invoke, overflow, words(pc, invoke, text)


def words(pc, invoke, text):
    return [text[pc + 4*i] for i in range(47)] + [text[invoke], text[invoke + 4]]


def fill(template, raw):
    return re.sub(r"\bW(\d+)\b", lambda m: hex(raw[int(m[1])]), template)


def certificate(stores, bl, invoke, overflow, raw):
    # Base b is SP at BL. Derive all saved-word observations from one byte RAM.
    output = (HERE / "Fields.antt.in").read_text()
    output += f"""
pub bypass : (W35 / 33554432 ≡ 10) × ({bl-12} + 4 * (W35 % 67108864) ≡ {overflow})
bypass = (refl, refl)

pub target : ({bl} + 4 * (W38 % 67108864) ≡ {invoke})
target = (branch {bl} {(invoke-bl)//4} omega omega).1

pub transfer : (m0 : Bytes) (x d : ℕ → ℕ) (sp limit : ℕ) →
    sp < 2 ^ 63 → 192 ≤ sp → sp % 16 ≡ 0 → limit ≤ sp - 192 →
    ((i : ℕ) → x i < 256 ^ 8) →
"""
    lets = "    let b = sp - 192 in\n"
    for i in range(18):
        k = i + 1 if i < 10 else 2*i - 8
        value = f"(x (rt W{k}))" if i < 10 else f"(d (rn W{k-1}))"
        lets += f"    let m{i+1} = store 8 m{i} (b + (32 + scaled W{k})) {value} in\n"
    lets += """    let m19 = store 8 m18 (b + 16) (x (rt W28)) in
    let m20 = store 8 m19 (b + 24) (x (rt2 W28)) in
    let arg = load 8 m20 (b + (192 - back W37)) in
    let m21 = store 8 m20 (b + scaled W40) ((arg % (2 ^ 63)) * 2) in
"""
    output += lets + """    (arg ≡ x 0) × (load 8 m21 (b + scaled W41) ≡ twice (x 0)) ×
    (load 8 m21 (b + (192 - back W42)) ≡ x 19) × (load 8 m21 (b + 16) ≡ x 29) ×
    (load 8 m21 (b + 24) ≡ x 30) × (b % 16 ≡ 0) × (limit ≤ b) ×
    (b + 16 + (W44 / 32768 % 128) * 8 + imm12 W45 ≡ sp)
transfer m0 x d sp limit fits room aligned ok bits =
""" + lets
    for reg, slot in [(0, 48), (19, 184), (29, 16), (30, 24)]:
        steps = []
        writes = stores + ([(0, "((arg % (2 ^ 63)) * 2)")] if reg else [])
        for i in reversed(range(len(writes))):
            offset, value = writes[i]
            if value == f"(x {reg})":
                steps.append(f"roundtrip 8 m{i} (b + {offset}) {value} (bits {reg})")
                break
            side = "load_before" if slot < offset else "load_after"
            steps.append(f"{side} 8 8 m{i} (b + {offset}) {value} (b + {slot}) omega")
        output += f"    let p{reg} : load 8 m{len(writes)} (b + {slot}) ≡ x {reg} =\n        "
        output += " ∙\n        ".join(steps) + " in\n"
    output += """    (p0, rw (p0, shift (x 0)) (roundtrip 8 m20 (b + 0) (twice (x 0)) (bounded (x 0))), p19, p29, p30, omega, omega, omega)
"""
    return fill(output, raw)


def check(directory, source, rejected=()):
    (directory / "src/Lib.antt").write_text(source)
    run = subprocess.run([os.environ.get("ANTT", "antt"), "check", "-j", "1",
                          "--no-cache", "--no-advice", "src/Lib.antt"],
                         cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True)
    names = set(re.findall(r"in `(bad-[a-zA-Z0-9_-]+)`", run.stdout))
    if (run.returncode != int(bool(rejected)) or names != set(rejected)
            or f"{len(rejected)} rejected, 0 with holes" not in run.stdout):
        raise RuntimeError(run.stdout)
    print(run.stdout.splitlines()[-1].split(";")[0])


def verify(work):
    project = json.loads((HERE / "antt-project.json").read_text())
    for key, path in project["mounts"].items():
        project["mounts"][key] = str((HERE / path).resolve())
    base = (HERE / "src/Lib.antt").read_text()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "src").mkdir()
        (root / "antt-project.json").write_text(json.dumps(project))
        for live, dead in (("first", "second"), ("second", "first")):
            inputs = inspect(work/live, live, dead)
            pc, invoke, overflow, text = inputs
            cert = certificate(*decode(*inputs))
            print(f"{live}: adapter {pc:#x} calls {invoke:#x}")
            check(root, base + "\n" + cert)
            for address in [pc + 4*i for i in (0, 28, 34, 37, 38, 41, 42, 44, 46)] + [invoke, invoke+4]:
                mutated = dict(text)
                mutated[address] ^= 1
                try:
                    decode(pc, invoke, overflow, mutated)
                except ValueError:
                    continue
                raise ValueError(f"accepted corrupted word at {address:#x}")
            # A legal STR encoding with D7 overwriting X0 must fail in AnTT.
            alias = dict(text)
            alias[pc + 26*4] = 0xf9000be6
            overlap = certificate(*decode(pc, invoke, overflow, alias))
            if overlap == cert:
                raise ValueError("missed alias")
            bad = {}
            for label, source in (
                ("alias", overlap),
                ("result", cert.replace("≡ twice (x 0)", "≡ x 0")),
                ("return", cert.replace("≡ x 30)", "≡ x 29)")),
            ):
                name = "bad-" + label
                bad[name] = ("pub transfer" + source.split("pub transfer")[1]).replace("transfer", name)
            # Bypass Python opcode checks and feed corrupted fields to AnTT.
            template = (HERE / "Fields.antt.in").read_text()
            for label, index, mask in [
                ("scratch", 0, 1024), ("saves", 1, 32), ("vectors", 25, 32),
                ("frame", 44, 1024), ("answer", 47, 65536), ("control", 38, 1 << 25)
            ]:
                raw = words(pc, invoke, text)
                raw[index] ^= mask
                block = template[template.index("pub " + label + " :"):].split("\n\n")[0]
                name = "bad-" + label
                bad[name] = fill(block.replace(label, name), raw)
            check(root, base + "\n" + "\n".join(bad.values()), bad)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--compiler", type=Path)
    group.add_argument("--retained", type=Path, help="directory containing first and second")
    args = parser.parse_args()
    if args.retained:
        verify(args.retained)
    else:
        with tempfile.TemporaryDirectory() as directory:
            transitive.check(args.compiler.resolve(), Path(directory), False, True, False)
            verify(Path(directory))
