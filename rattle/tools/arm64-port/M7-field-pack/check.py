#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the register field fold, optionally against two real ARM64 builds."""
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
PORT = HERE.parent
PARAMS = {
    "rmif": (0, 15, 0xba000400),
    "spread_lane": (1, 31, 0x4e080400),
    "sign_lanes": (1, 31, 0x6f410400),
}


def witnesses(n, reg, mask, const, old, new):
    lo, hi = const & 65535, const >> 16
    k = mask.bit_length()
    args = f"{reg} {1 - reg} {k} {lo} {hi}"
    i = 2 * (k - 4) + reg
    path = f"(all-orders {lo} {hi} omega omega).{i}"
    text = f"""
pub result-{n} : SameReturn {args}
result-{n} = adapter {args} {path}
"""
    neg = []
    for b, form, row in (("old", "longer", old), ("new", "shorter", new)):
        def claim(values, name):
            words = "[ " + ", ".join(map(hex, values)) + " ]"
            if isinstance(n, int):
                expected = f"image ({form} {args}) ++ [ 0xd65f03c0 ] ≡ {words}"
                proof = "refl"
            else:
                pc, trap, brk = row[1:]
                imm = values[5] & 0x3ffffff
                expected = f"Exact {pc} {trap} {brk} {imm} ({form} {args}) {words}"
                proof = "(omega, refl, (refl, refl))"
            return f"\npub {name} : {expected}\n{name} = {proof}\n"
        actual = row if isinstance(n, int) else row[0]
        text += claim(actual, f"{b}-{n}")
        # Change a destination register, and, on linked inputs, keep a
        # syntactically valid B but send it to the wrong BRK destination.
        for j in ([0] if isinstance(n, int) else [5, 7, len(actual) - 4]):
            altered = actual.copy()
            altered[j] ^= 1
            name = f"wrong-{b}-{n}-{j}"
            neg.append((name, claim(altered, name)))
    return text, neg


def read_code(path):
    data = path.read_bytes()
    text = runpy.run_path(str(PORT/"M7-writes/measure.py"))["section"](data)
    commands = subprocess.check_output(["otool", "-l", path], text=True)
    addr, = re.findall(r"sectname __text\s+segname __TEXT\s+addr (0x[0-9A-Fa-f]+)", commands)
    start = int(addr, 16)
    table = subprocess.check_output(["nm", "-n", path], text=True)

    def symbol(name):
        val, = re.findall(r"^([0-9a-f]+) [Tt] " + re.escape(name) + "$", table, re.M)
        pc = int(val, 16)
        if pc % 4 or not start <= pc <= start + len(text) - 4:
            raise ValueError((name, pc))
        return pc

    trap = symbol("_overflow")
    brk = struct.unpack_from("<I", text, trap - start)[0]
    result = {}
    for name in (*PARAMS, "compare_lanes"):
        pc = symbol("app::" + name)
        offset = pc - start
        words = []
        for at in range(offset, offset + 512, 4):
            w = struct.unpack_from("<I", text, at)[0]
            words.append(w)
            if w == 0xd65f03c0:
                break
        else:
            raise ValueError("no return in " + name)
        result[name] = words, pc, trap, brk
    return result


def native(folder):
    exe = folder/"native"
    subprocess.run(["codesign", "--verify", exe], check=True)
    obj = read_code(folder/"native.o")
    linked = read_code(exe)
    for key, (words, pc, trap, brk) in obj.items():
        actual, base, handler, stop = linked[key]
        if words != actual or base - pc != handler - trap or stop != brk:
            raise ValueError(f"object and executable differ at {key}")
    return linked


def check_pair(old, new):
    for f in ("fields.rt", "source.rt"):
        if (old/f).read_bytes() != (new/f).read_bytes():
            raise ValueError("different source for " + f)
    # Different compiler revisions have distinct version stamps.
    def mir(root):
        stamp, payload = (root/"source.mir").read_bytes().split(b"\n", 1)
        if not re.fullmatch(rb"rattle [0-9a-f]{16} mir", stamp):
            raise ValueError("unexpected MIR version record")
        return payload
    if mir(old) != mir(new):
        raise ValueError("different input MIR")
    before, after = native(old), native(new)
    # Only the displacement of the guard branch may change in the control.
    for table in (before, after):
        xs, pc, target, brk = table["compare_lanes"]
        guard = 0x14000000 | ((target - pc - 20) // 4 & 0x3ffffff)
        if len(xs) != 55 or xs[5] != guard or brk != 0xd4200000:
            raise ValueError("unexpected guard or size in control")
    a, b = before["compare_lanes"][0], after["compare_lanes"][0]
    if a[:5] + a[6:] != b[:5] + b[6:]:
        raise ValueError("unexpected changes in control")
    for key, params in PARAMS.items():
        yield witnesses(key.replace("_", "-"), *params, before[key], after[key])


def verify(folder, cases):
    src = folder/"src"
    src.mkdir()
    config = json.loads((HERE/"antt-project.json").read_text())
    config["mounts"] = {k: str((HERE/v).resolve()) for k, v in config["mounts"].items()}
    (folder/"antt-project.json").write_text(json.dumps(config))
    good = (HERE/"src/Lib.antt").read_text()
    bad = []
    for claims, neg in cases:
        good += claims
        bad.extend(neg)
    program = src/"Lib.antt"
    program.write_text(good)
    antt = os.getenv("ANTT", str(PORT.parents[1]/"build/cargo-mac/release/antt"))
    cmd = [antt, "check", "--no-cache", "-j", "1", program]
    output = subprocess.run(cmd, cwd=folder, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if output.returncode or "0 rejected, 0 with holes" not in output.stdout:
        raise ValueError(output.stdout[:2500])
    print(output.stdout.splitlines()[0], flush=True)
    for start in range(0, len(bad), 12):
        group = bad[start:start+12]
        program.write_text(good + "".join(v for _, v in group))
        trial = subprocess.run(cmd, cwd=folder, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if trial.returncode != 1 or not all(
                any("TypeMismatch:" in line and f"in `{name}`" in line for line in trial.stdout.splitlines())
                for name, _ in group):
            raise ValueError("missing expected failure\n" + trial.stdout[:1800])
    print(f"AnTT rejected {len(bad)} changed encodings", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, help="older M6-lookup/fields.py --native work directory")
    parser.add_argument("--after", type=Path, help="new M6-lookup/fields.py --require-fold work directory")
    args = parser.parse_args()
    if bool(args.before) != bool(args.after):
        parser.error("supply both --before and --after")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        test = runpy.run_path(str(PORT/"M6-lookup/fold.py"))["test"]
        cases = [witnesses(i, *row) for i, row in enumerate(test(root))]
        if args.before:
            cases.extend(check_pair(args.before, args.after))
        verify(root, cases)


if __name__ == "__main__":
    main()
