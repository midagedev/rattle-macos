#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Prove scalar spill removal and compare optional old/new O3 compiler objects."""
import argparse
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = (HERE/"src/Lib.antt").read_text()
OPS = [("mul", "*", "6.0"), ("div", "/", "1.5"), ("add", "+", "5.0"), ("sub", "-", "1.0")]


def check(directory, source, rejected=()):
    (directory/"src/Lib.antt").write_text(source)
    run = subprocess.run([os.environ.get("ANTT", "antt"), "check", "-j", "1",
                          "--no-cache", "--no-advice", "src/Lib.antt"],
                         cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True)
    names = set(re.findall(r"in `(bad-[a-zA-Z0-9_-]+)`", run.stdout))
    if (run.returncode != int(bool(rejected)) or names != set(rejected)
            or f"{len(rejected)} rejected, 0 with holes" not in run.stdout):
        raise RuntimeError(run.stdout)
    print(run.stdout.splitlines()[-1].split(";")[0])


def build(work, compiler, label):
    functions, tests = [], []
    for width in (32, 64):
        for name, symbol, value in OPS:
            ty, fn = f"f{width}", f"{name}{width}"
            functions.append(f"#[inline(never)]\nfn {fn}(x:{ty}, y:{ty}) -> {ty} {{ x {symbol} y }}")
            tests.append(f"if {fn}(3.0,2.0) != {value} {{ return 1; }}")
    (work/"main.rt").write_text("\n".join(functions + ["fn main() -> u8 {"] + tests + ["42 }"]))
    out = work/(label+".o")
    subprocess.run([compiler.resolve(), "build", "--threads", "1", "--crate-name", "app",
                    "--output", out, "--unproved", "--target", "aarch64-macos",
                    "-O3", "--whole-program", "app=main.rt"], cwd=work, timeout=60, check=True)
    bodies = work/(label+".rtb")
    rto = work/(label+".rto")
    common = ["--threads", "1", "--crate-name", "app", "--target", "aarch64-macos"]
    subprocess.run([compiler.resolve(), "bodies", *common, "--output", bodies, "main.rt"],
                   cwd=work, timeout=60, check=True)
    subprocess.run([compiler.resolve(), "object", *common, "--output", rto,
                    "-O3", "--whole-program", bodies], cwd=work, timeout=60, check=True)
    check_serialized(rto.read_bytes(), label == "1")
    return out


def image(path):
    symbols, text = {}, {}
    for row in subprocess.check_output(["nm", "-n", path], text=True).splitlines():
        fields = row.split()
        if len(fields) == 3 and fields[1] in ("T", "t"):
            symbols[fields[2]] = int(fields[0], 16)
    for line in subprocess.check_output(["otool", "-t", path], text=True).splitlines():
        fields = line.split()
        if fields and re.fullmatch("[a-f0-9]{16}", fields[0]):
            for i, word in enumerate(fields[1:]):
                text[int(fields[0], 16) + 4*i] = int(word, 16)
    return symbols, text


def template(precision, kind, short):
    op = 0x1e210800 + (precision << 22) + (kind << 12)
    prologue = [0xa9bf7bfd, 0x910003fd, 0xd100c3a6, 0xeb1b00df, 0x5400004a, None, 0x910000df]
    epilogue = [0x9e6700c0, 0x910003bf, 0xa8c17bfd, 0xd65f03c0]
    if short:
        before = [0x9e660023] + ([] if precision else [0xd3407c63]) + [0x9e670061]
        after = []
    else:
        extract = [] if precision else [0xd3407cc6]
        before = [0x9e660006, *extract, 0xf81e83a6, 0x9e660026, *extract, 0xf81e03a6,
                  0xf85e83a6, 0xf85e03a3, 0x9e6700c0, 0x9e670061]
        after = [0xf81d83a6, 0xf85d83a6]
    words = prologue + before + [op, 0x9e660006 if precision else 0x1e260006] + after + epilogue
    return words, len(prologue) + len(before)


def check_serialized(data, short):
    # Independent fixture fingerprint. Every unique length-prefixed body
    # must have one relocation at byte 20. The linked target is checked
    # separately against the actual Mach-O symbols.
    for precision in range(2):
        for kind in range(4):
            words, _ = template(precision, kind, short)
            words[5] = 0x14000000
            if len(words) % 2:
                words.append(0)
            length = 64 if short else 104 - 8*precision
            body = struct.pack("<I", length) + struct.pack(f"<{len(words)}I", *words)
            pattern = body + struct.pack("<BI", 1, 20)
            if data.count(pattern) != 1:
                raise ValueError(f"missing unique aligned {length}-byte body for {OPS[kind][0]}, "
                                 f"precision {precision}, shortened={short}")
            if kind == 0 and precision:
                # Flip a bit in the zero padding. No valid fingerprint may remain.
                start = data.index(pattern)
                changed = bytearray(data)
                changed[start+length] ^= 1
                if pattern in changed:
                    raise ValueError("matched a corrupt alignment word")


def site(index, precision, kind, old=None, new=None):
    claims, ops = [], []
    for short, artifact in enumerate((old, new)):
        expected, position = template(precision, kind, short)
        if artifact is None:
            pc, overflow = 0, 1024
            words = expected.copy()
            words[5] = 0x14000000 + (overflow-20)//4
        else:
            pc, overflow, text = artifact
            words = [text[pc+4*i] for i in range(len(expected))]
        for i, (word, match) in enumerate(zip(words, expected, strict=True)):
            if match is None:
                negative = int(pc+20 > overflow)
                claims.extend([f"({word} / 33554432 ≡ {10+negative})",
                               f"({pc+20} + 4 * ({word} % 67108864) ≡ {overflow} + {negative} * 268435456)"])
            elif i == position:
                claims.append(f"({word} + 0 ≡ opcode {precision} {kind})")
            else:
                claims.append(f"({word} + 0 ≡ {match})")
        ops.append(words[position])
    name = f"site{index}"
    code = ""
    for i in range(0, len(claims), 8):
        group = claims[i:i+8]
        code += f"\npub {name}words{i} : " + " × ".join(group) + "\n"
        code += f"{name}words{i} = (" + ", ".join(["refl"]*len(group)) + ")\n"
    norm = "low64" if precision else "low32"
    bits = "double" if precision else "(λ n. (single n).0)"
    return code + f"""
pub {name} : (m : Bytes) (b fp lr q0 q1 : ℕ) (f : Op) →
    fp < 256 ^ 8 → lr < 256 ^ 8 →
    let pair = store 8 (store 8 m (b + 48) fp) (b + 48 + 8) lr in
    let a = store 8 pair (b + 24) ({norm} q0) in
    let c = store 8 a (b + 16) ({norm} q1) in
    let raw = f {ops[0]} (load 8 c (b + 24)) (load 8 c (b + 16)) in
    let result = load 8 (store 8 c (b + 8) ({norm} raw)) (b + 8) in
    result ≡ {norm} (f {ops[1]} ({norm} q0) ({norm} q1))
{name} m b fp lr q0 q1 f fits link =
    (preserved m b fp lr q0 q1 {ops[0]} {norm} f fits link {bits}).3
"""


def certificates(old, new, all_ops):
    symbols, text = image(old)
    after, changed = image(new)
    sites = []
    found = set()
    for precision in range(2):
        for kind in range(4):
            words, pos = template(precision, kind, False)
            for name, pc in symbols.items():
                if not name.startswith("app::") or text.get(pc+4*pos) != words[pos]:
                    continue
                if all_ops and name != f"app::{OPS[kind][0]}{64 if precision else 32}":
                    raise ValueError(f"wrong fixture opcode in {name}")
                found.add((precision, kind))
                sites.append(site(len(sites), precision, kind,
                                  (pc, symbols["_overflow"], text),
                                  (after[name], after["_overflow"], changed)))
                print(f"{name}: {len(words)} -> {len(template(precision, kind, True)[0])} words")
    if {p for p, k in found} != {0, 1} or (all_ops and len(found) != 8):
        raise ValueError(f"found {len(sites)} scalar candidates")
    return "".join(sites)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--compilers", nargs=2, type=Path, metavar=("ORIGINAL", "SCALAR"))
    mode.add_argument("--objects", nargs=2, type=Path, metavar=("ORIGINAL", "SCALAR"))
    options = parser.parse_args()
    project = json.loads((HERE/"antt-project.json").read_text())
    for key, path in project["mounts"].items():
        project["mounts"][key] = str((HERE/path).resolve())
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work/"src").mkdir()
        (work/"antt-project.json").write_text(json.dumps(project))
        if options.compilers:
            old, new = [build(work, compiler, str(i)) for i, compiler in enumerate(options.compilers)]
            cert = certificates(old, new, True)
        elif options.objects:
            cert = certificates(*options.objects, False)
        else:
            cert = "".join(site(i, i//4, i%4) for i in range(8))
        check(work, SOURCE + cert)

        bad = {}
        for label, theorem, old, wrong in [
            ("order", "preserved", "f op lhs rhs", "f op rhs lhs"),
            ("opcode", "preserved", "f op lhs rhs", "f (op + 4096) lhs rhs"),
            ("rhs", "preserved", "let rhs = load 8 c (b + 16)", "let rhs = load 8 c (b + 24)"),
            ("result", "preserved", "load 8 endRam (b + 8) in", "load 8 endRam (b + 16) in"),
            ("link", "preserved", "(b + 8) (norm raw)", "(b + 48 + 8) (norm raw)"),
            ("high", "transfers", "low32 (low64 v)", "low64 v"),
            ("limit", "frame", "limit ≤ sp - 64", "limit ≤ sp - 48"),
            ("offset", "frame", "b + 24", "b + 16"),
            ("pad", "padding", "short + 4 * precision", "short"),
            ("operand", "fields", "65536 % 32 ≡ 1", "65536 % 32 ≡ 0"),
        ]:
            name = "bad-" + label
            block = SOURCE[SOURCE.index("pub " + theorem + " :"):].split("\n\n")[0]
            if old not in block:
                raise ValueError(old)
            bad[name] = block.replace(old, wrong).replace(theorem, name)
        # Challenge the emitted-word certificates, independently of the
        # abstract byte theorem. Replace D1 restoration by NOP even in f64.
        for precision in (0, 1):
            for label, target, substitute in (
                ("d1", 0x9e670061, 0xd503201f),
                ("fp", 0x1e213800 + (precision << 22), 0x1e212800 + (precision << 22)),
                ("overflow", 0x14000000 + (1024-20)//4, 0x14000000),
            ):
                index = f"mut{precision}{label}"
                sample = site(index, precision, 3)
                needle = f"({target} "
                block = next(part for part in reversed(sample.split("\n\n"))
                             if needle in part and "words" in part)
                name = "bad-" + index
                original = block.strip().split()[1]
                bad[name] = block.replace(original, name).replace(needle, f"({substitute} ")
        check(work, SOURCE + "\n".join(bad.values()), bad)


if __name__ == "__main__":
    main()
