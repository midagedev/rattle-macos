# SPDX-License-Identifier: Apache-2.0
"""Offline, closed-fixture C to Rattle candidate lookup. Never execute the C input."""
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import struct
import subprocess
import sys
import tempfile

from check import fingerprint, run

# Deliberately different names and widths from the Rattle fixture.
SOURCE = """
unsigned first(unsigned p, unsigned q) { return p & (p | q); }
unsigned second(unsigned a, unsigned b) { return a | (a & b); }
unsigned changed(unsigned x, unsigned y) { return x & (x ^ y); }
unsigned other(unsigned x, unsigned y) { return x & (y | y); }
unsigned swapped(unsigned x, unsigned y) { return y & (y | x); }
unsigned effect(volatile unsigned x, unsigned y) { return x & (x | y); }
unsigned read_value(void);
unsigned call(unsigned x, unsigned y) { return x & (x | read_value()); }
"""


def shape(node, params):
    kind = node["kind"]
    children = node.get("inner", [])
    if node.get("type", {}).get("qualType") != "unsigned int":
        return None
    if kind == "ParenExpr" or (kind == "ImplicitCastExpr" and node["castKind"] == "LValueToRValue"):
        return shape(children[0], params)
    if kind == "DeclRefExpr" and node["referencedDecl"]["id"] in params:
        return [(0, 0, node["referencedDecl"]["id"].encode(), 0)]
    if kind != "BinaryOperator" or node["opcode"] not in ("&", "|", "^"):
        return None
    left, right = (shape(c, params) for c in children)
    if not left or not right:
        return None
    op = node["opcode"]
    return [(36, 6, b"", 3), *left, (0, {"&": 80, "|": 81, "^": 82}[op], op.encode(), 0), *right]


def machine_code(obj):
    # The fixture has a single zero-based text section and no local functions.
    section = runpy.run_path(str(Path(__file__).resolve().parents[1]/"M7-writes/measure.py"))["section"]
    code = section(obj.read_bytes())
    symbols = subprocess.check_output(["nm", "-n", obj], text=True)
    starts = [(int(a, 16), n) for a, n in re.findall(r"^([0-9a-fA-F]+) T _(\w+)$", symbols, re.M)]
    if len(starts) != 7 or starts[0][0] or len(set(n for _, n in starts)) != 7:
        raise ValueError("unexpected fixture symbols")
    result = {}
    for (start, name), (end, _) in zip(starts, starts[1:] + [(len(code), None)]):
        if not start < end <= len(code) or end % 4:
            raise ValueError("invalid symbol extent")
        result[name] = (start, tuple(w for w, in struct.iter_unpack("<I", code[start:end])))
    return result


def hints(work):
    def clang(*args):
        return subprocess.check_output(["clang", "-arch", "arm64", "-x", "c", *args, "-"], input=SOURCE, text=True)
    ast = json.loads(clang("-Xclang", "-ast-dump=json", "-fsyntax-only"))
    ir = clang("-O3", "-S", "-emit-llvm", "-o", "-")
    obj = work/"hints.o"
    clang("-O3", "-c", "-o", obj)
    code = machine_code(obj)
    bic = {}
    found, accepted = {}, set()
    for fn in ast["inner"]:
        if fn["kind"] != "FunctionDecl" or not fn.get("inner"):
            continue
        parts = fn["inner"]
        if [c["kind"] for c in parts] != ["ParmVarDecl", "ParmVarDecl", "CompoundStmt"]:
            continue
        if any(c["type"]["qualType"] != "unsigned int" for c in parts[:2]):
            continue
        statements = parts[2]["inner"]
        if len(statements) != 1 or statements[0]["kind"] != "ReturnStmt":
            continue
        expr = statements[0]["inner"][0]
        tree = shape(expr, {p["id"] for p in parts[:2]})
        if not tree or expr.get("opcode") not in ("&", "|"):
            continue
        # Match only a complete one-instruction function returning argument zero.
        name = fn["name"]
        body = re.search(r"^define [^\n]*@" + re.escape(name) +
                         r"\([^\n]*\) [^{\n]*\{\s*ret i32 %0\s*\}", ir, re.M)
        offset, words = code[name]
        key = fingerprint([(60, 6, b"", 1), *tree])
        if words == (0x0a210000, 0xd65f03c0):
            bic[name] = key
            print(f"C {name} at {offset:#x}: BIC W0,W0,W1; RET -> {key}")
        if body and words == (0xd65f03c0,):
            found[key] = {"&": "and", "|": "or"}[expr["opcode"]]
            accepted.add(name)
    if accepted != {"first", "second"} or len(found) != 2:
        raise ValueError(("unexpected Clang candidates", accepted))
    if set(bic) != {"changed"}:
        raise ValueError(("unexpected BIC candidates", bic))
    return found, bic["changed"]


def prove(work, before, after, linked):
    original = work/"original.mir"
    candidate = work/"candidate.mir"
    original.write_bytes(before)
    candidate.write_bytes(after)
    driver = Path(__file__).resolve().parent.parent/"M7-absorb/check.py"
    cmd = [sys.executable, "-B", driver, "--mir", original, "--candidate"]
    # A valid envelope is insufficient. Supply an unchanged function body.
    bad = subprocess.run([*cmd, original], text=True, capture_output=True)
    if bad.returncode == 0 or "candidate differs from proved rewrites" not in bad.stderr:
        raise ValueError("unexpected verdict for unchanged candidate", bad.stderr)
    bic = driver.parent.parent/"M7-bic/check.py"
    subprocess.run([sys.executable, "-B", bic, "--mir", original], check=True)
    cmd.append(candidate)
    if linked:
        out = work/"linked"
        subprocess.run([sys.executable, "-B", Path(__file__).with_name("native.py"),
                        os.environ["RATTLE_BIN"], "--work", out, "--bic"], check=True)
        cmd.extend(["--object", out/"native.o", "--executable", out/"native"])
    subprocess.run(cmd, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe")
    parser.add_argument("--prove", action="store_true", help="run AnTT on the exact before/after bodies")
    parser.add_argument("--linked", action="store_true", help="also run baseline and O3 and check signed ARM64 code")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        before, after = run(args.probe, work, *hints(work))
        if args.prove or args.linked:
            prove(work, before, after, args.linked)
