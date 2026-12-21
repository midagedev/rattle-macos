# SPDX-License-Identifier: Apache-2.0
"""Offline, closed-fixture C to Rattle candidate lookup. Never execute the C input."""
import json
from pathlib import Path
import re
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


def hints():
    def clang(*args):
        return subprocess.check_output(["clang", "-x", "c", *args, "-"], input=SOURCE, text=True)
    ast = json.loads(clang("-Xclang", "-ast-dump=json", "-fsyntax-only"))
    ir = clang("-O3", "-S", "-emit-llvm", "-o", "-")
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
        if body:
            key = fingerprint([(60, 6, b"", 1), *tree])
            found[key] = {"&": "and", "|": "or"}[expr["opcode"]]
            accepted.add(name)
    if accepted != {"first", "second"} or len(found) != 2:
        raise ValueError(("unexpected Clang candidates", accepted))
    return found


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(sys.argv[1], Path(tmp), hints())
