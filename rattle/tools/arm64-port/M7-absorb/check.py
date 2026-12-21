# SPDX-License-Identifier: Apache-2.0
"""Prove absorption and optionally specialize to all M6-lookup packed bodies."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def ty(t):
    if t[:2] == ("Ty", "Int") and t[2] in (("IntTy", "U32"), ("IntTy", "U64")):
        return f"(Ty.int {t[2][1].lower()})"
    return {("Ty", "NonNull"): "Ty.non_null", ("Ty", "Unit"): "Ty.unit",
            ("Ty", "RawPointer"): "Ty.raw_pointer", ("Ty", "Usize"): "Ty.usize"}[t]


def copy(operand):
    if operand[:2] != ("Operand", "Copy") or operand[2][0] != "Local":
        raise ValueError(operand)
    return f"(copy {operand[2][1]})"


def statement(s):
    if s[:2] == ("Statement", "Return"):
        return f"return {copy(s[2])}"
    if s[:2] != ("Statement", "Assign") or s[2][0] != "Local":
        raise ValueError(s)
    expr = s[3]
    if expr[:2] == ("Rvalue", "Operand"):
        rhs = f"operand {copy(expr[2])}"
    elif expr[:2] == ("Rvalue", "Binary"):
        op = {("BinaryOp", "BitAnd"): "bit_and", ("BinaryOp", "BitOr"): "bit_or"}[expr[2]]
        rhs = f"binary {op} {ty(expr[3])} {copy(expr[4])} {copy(expr[5])}"
    else:
        raise ValueError(expr)
    return f"assign {s[2][1]} ({rhs})"


def types(ts):
    if ts[0] != "*Ty":
        raise ValueError(ts)
    return "(" + " ∷ ".join([*map(ty, ts[1:]), "[]"]) + ")"


def function(fn):
    if (fn[:3] != ("Function", "Function", ("Generics", "Generics", ("u32", 0), ("*Term",)))
            or fn[6] != ("Entry", "Start") or fn[7][0] != "Body"):
        raise ValueError(fn)
    body = " ⨾ ".join([*map(statement, fn[7][1:]), "skip"])
    return f"""(record {{ generics = empty-generics; parameters = {types(fn[3])};
    result = {ty(fn[4])}; variables = {types(fn[5])}; body = {body} }})"""


def witnesses(path):
    sys.path.insert(0, str(HERE.parent/"M6-lookup"))
    from check import rewrite, functions, encode
    source = {name: (raw, fn) for _, name, raw, fn in functions(path)}
    extra = """
abbrev pub empty-generics : Generics
empty-generics = record { parameter_count = 0; terms = [] }
"""
    for width in (32, 64):
        raw, identity = source[f"source::return{width}"]
        for rule in ("and", "or"):
            _, fn = source[f"source::keep_{rule}{width}"]
            changed = rewrite(fn, rule)
            if changed != identity or encode(changed) != raw:
                raise ValueError((width, rule, "rewrite mismatch"))
            rest = types(("*Ty", *identity[5][2:]))
            label = f"image-{rule}{width}"
            extra += f"""
pub {label} : (decls : Declarations) (result : Concrete) (x y : ℕ) →
    x < 2 ^ {width} → y < 2 ^ {width} →
    let args = val u{width} x ∷ val u{width} y ∷ [] in
    denotation decls {function(fn)} [] args result
    ≡ denotation decls {function(changed)} [] args result
{label} decls result x y a b =
    tree-{rule}{width} decls empty-generics {rest} [] result x y a b
"""
    for name in ("other", "changed"):
        for rule in ("and", "or"):
            if rewrite(source[f"source::{name}"][1], rule) is not None:
                raise ValueError((name, rule, "unrelated function accepted"))
    return extra


def main(path):
    source = (HERE/"src/Lib.antt").read_text()
    extra = witnesses(path) if path else ""
    project = json.loads((HERE/"antt-project.json").read_text())
    project["mounts"] = {k: str((HERE/v).resolve()) for k,v in project["mounts"].items()}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"antt-project.json").write_text(json.dumps(project))
        (root/"src").mkdir()
        lib = root/"src/Lib.antt"
        cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-cache", "--no-advice", lib]
        lib.write_text(source + extra)
        subprocess.run(cmd, check=True, timeout=300)
        mutations = {}
        for width in (32, 64):
            for outer in ("and", "or"):
                name = f"wrong-{outer}{width}"
                mutations[name] = f"""
pub {name} : SameTree u{width} {width} bit_{outer} bit_{outer}
{name} = tree-{outer}{width}
"""
        if extra:
            for name, old, replacement in [
                ("wrong-copy", "operand (copy 0)", "operand (copy 1)"),
                ("extra-abort", "assign 3", "Statement.abort type_overflow ⨾ assign 3"),
                ("wrong-inner", "(copy 0) (copy 1)", "(copy 1) (copy 1)"),
                ("wrong-return", "return (copy 2)", "return (copy 3)"),
                ("wrong-outer", "(copy 0) (copy 3)", "(copy 1) (copy 3)"),
            ]:
                item = extra[extra.index("pub image-and32"):extra.index("pub image-or32")]
                if old not in item:
                    raise ValueError(old)
                mutations[name] = item.replace("image-and32", name).replace(old, replacement, 1)
        imports = "from RattleLanguage.Syntax use Statement\n" if extra else ""
        lib.write_text(imports + source + extra + "\n".join(mutations.values()))
        p = subprocess.run(cmd, text=True, capture_output=True, timeout=300)
        log = p.stdout + p.stderr
        errors = [line for line in log.splitlines() if "TypeMismatch:" in line]
        missing = [k for k in mutations if not any(f"in `{k}`" in line for line in errors)]
        if p.returncode != 1 or missing:
            raise ValueError((missing, log[:900]))
        print(f"Rejected {len(mutations)} proof mutations, checked {4 if path else 0} packed rewrites")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mir", type=Path)
    main(parser.parse_args().mir)
