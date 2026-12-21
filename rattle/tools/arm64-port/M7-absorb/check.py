# SPDX-License-Identifier: Apache-2.0
"""Prove absorption and optionally specialize to all M6-lookup packed bodies."""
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


def entries(obj):
    if obj:
        section = runpy.run_path(str(HERE.parent/"M7-writes/measure.py"))["section"]
        text = section(obj.read_bytes())
        names = subprocess.check_output(["nm", "-n", obj], text=True)
    for width in (32, 64):
        for rule in ("and", "or"):
            if obj:
                label = f"app::keep_{rule}{width}"
                offsets = re.findall(rf"^([0-9a-fA-F]+) [Tt] {label}$", names, re.M)
                start, = [int(s, 16) for s in offsets
                          if bytes(text[int(s, 16):int(s, 16)+4]) == bytes.fromhex("fd7bbfa9")]
                words = struct.unpack_from("<6I", text, start+28)
            else:
                words = (0x2a0003e0 if width == 32 else 0xaa0003e0, 0x14000001,
                         0xaa0003e6, 0x910003bf, 0xa8c17bfd, 0xd65f03c0)
            yield rule, width, words


def native(label, rule, width, words):
    inner = "and" if rule == "or" else "or"
    args = f"u{width} {width} bit_{rule} bit_{inner} " + " ".join(map(str, words))
    return f"""
pub {label} : Native {args}
{label} = connect {args} keep-{rule}{width}
    (refl, refl, refl, refl, refl, refl) (λ h. grind)
"""


def main(path, obj):
    cases = list(entries(obj))
    source = (HERE/"src/Lib.antt").read_text()
    for rule, width, words in cases:
        source += native(f"cpu-{rule}{width}", rule, width, words)
    extra = witnesses(path) if path else ""
    project = json.loads((HERE/"antt-project.json").read_text())
    project["mounts"] = {k: str((HERE/v).resolve()) for k,v in project["mounts"].items()}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"antt-project.json").write_text(json.dumps(project))
        (root/"src").mkdir()
        (root/"src/Adapter.antt").write_text((HERE/"src/Adapter.antt").read_text())
        lib = root/"src/Lib.antt"
        cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-cache", "--no-advice", lib]
        lib.write_text(source + extra)
        subprocess.run(cmd, check=True, timeout=300)
        mutations = {}
        for i, mask in enumerate((1 << 31, 1, 1 << 16, 32, 1 << 15, 32)):
            rule, width, words = cases[i % 4]
            changed = list(words)
            changed[i] ^= mask
            name = f"wrong-word-{i}"
            mutations[name] = native(name, rule, width, changed)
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
        print("Checked four", "Mach-O" if obj else "model", "adapter tails")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mir", type=Path)
    parser.add_argument("--object", type=Path, help="M6 native Mach-O with app::keep_* bodies")
    args = parser.parse_args()
    main(args.mir, args.object)
