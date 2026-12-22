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


def witnesses(path, candidate=None):
    sys.path.insert(0, str(HERE.parent/"M6-lookup"))
    from check import rewrite, functions, encode, splice
    records = list(functions(path))
    source = {name: (raw, fn) for _, name, raw, fn in records}
    if candidate is not None:
        updates = {}
        for key, name, raw, fn in records:
            match = re.fullmatch(r"source::keep_(and|or)(32|64)", name)
            if match:
                replacement = rewrite(fn, match[1])
                if replacement is None:
                    raise ValueError(("unrecognized MIR", name))
                updates[key] = ("function", name.encode(), encode(replacement))
        if (len(source) != len(records) or len(updates) != 4
                or splice(path.read_bytes(), updates) != candidate.read_bytes()):
            raise ValueError("candidate differs from proved rewrites")
        print("Exact candidate image matched four checked rewrites", flush=True)
    extra = """
abbrev pub empty-generics : Generics
empty-generics = record { parameter_count = 0; terms = [] }
"""
    compact = ""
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
            if len(fn[5]) != 11 or fn[5][3:] != identity[5][2:]:
                raise ValueError((width, rule, "expected eight shared trailing locals"))
            short = (*fn[:5], fn[5][:3], *fn[6:])
            simple = (*identity[:5], identity[5][:2], *identity[6:])
            a, b, ret = short[7][1:]
            ordered = (*short[:7], ("Body", (*a[:2], ("Local", 2), a[3]),
                                    (*b[:2], ("Local", 3), (*b[3][:5], ("Operand", "Copy", ("Local", 2)))),
                                    (*ret[:2], ("Operand", "Copy", ("Local", 3)))))
            compact += f"""
pub compact-{rule}{width} : (decls : Declarations) (result : Concrete) (x y : ℕ) →
    x < 2 ^ {width} → y < 2 ^ {width} →
    let args = val u{width} x ∷ val u{width} y ∷ [] in
    denotation decls {function(short)} [] args result
    ≡ denotation decls {function(simple)} [] args result
compact-{rule}{width} decls result x y a b =
    tree-{rule}{width} decls empty-generics [] [] result x y a b

"""
            for kind, target, projection in (("trim", short, 0), ("ordered", ordered, 2)):
                compact += f"""
pub {kind}-{rule}{width} : (decls : Declarations) (result : Concrete) (x y : ℕ) →
    x < 2 ^ {width} → y < 2 ^ {width} →
    let args = val u{width} x ∷ val u{width} y ∷ [] in
    denotation decls {function(fn)} [] args result
    ≡ denotation decls {function(target)} [] args result
{kind}-{rule}{width} decls result x y a b =
    let prev : Function = {function(fn)} in
    let args = val u{width} x ∷ val u{width} y ∷ [] in
    λ i. prologue prev (or_fault (context_of decls prev []) >>= λ c.
        cond (goes_on c prev args result)
            (or_fault (check_result c prev result) >>= λ _.
                ((keep-{rule}{width} c empty-generics {rest} x y a b).0 ∙
                 sym (keep-{rule}{width} c empty-generics [] x y a b).{projection}) i)
            (aborting type_overflow))
"""
    for name in ("other", "changed"):
        for rule in ("and", "or"):
            if rewrite(source[f"source::{name}"][1], rule) is not None:
                raise ValueError((name, rule, "unrelated function accepted"))
    return extra + compact


def entries(obj, prefix_obj):
    artifact = obj or prefix_obj
    if artifact:
        section = runpy.run_path(str(HERE.parent/"M7-writes/measure.py"))["section"]
        text = section(artifact.read_bytes())
        names = subprocess.check_output(["nm", "-n", artifact], text=True)
        target, = re.findall(r"^([0-9a-fA-F]+) [Tt] _overflow$", names, re.M)
        handler = int(target, 16)
        trap, = struct.unpack_from("<I", text, handler)
    else:
        start, handler, trap = 0x2950, 0x2c90, 0xd4200000
        prefix = (0xa9bf7bfd, 0x910003fd, 0xd100c3a6, 0xeb1b00df,
                  0x5400004a, 0x140000cb, 0x910000df)
    for width in (32, 64):
        for rule in ("and", "or"):
            if artifact:
                label = f"app::keep_{rule}{width}"
                offsets = re.findall(rf"^([0-9a-fA-F]+) [Tt] {label}$", names, re.M)
                start, = [int(s, 16) for s in offsets
                          if bytes(text[int(s, 16):int(s, 16)+4]) == bytes.fromhex("fd7bbfa9")]
                prefix = struct.unpack_from("<7I", text, start)
            if obj:
                words = struct.unpack_from("<6I", text, start+28)
            else:
                words = (0x2a0003e0 if width == 32 else 0xaa0003e0, 0x14000001,
                         0xaa0003e6, 0x910003bf, 0xa8c17bfd, 0xd65f03c0)
            yield rule, width, words, (start, handler, *prefix, trap)


def native(label, rule, width, words):
    inner = "and" if rule == "or" else "or"
    args = f"u{width} {width} bit_{rule} bit_{inner} " + " ".join(map(str, words))
    return f"""
pub {label} : Native {args}
{label} = connect {args} keep-{rule}{width}
    (refl, refl, refl, refl, refl, refl) (λ h. grind)
"""


def guard(label, rule, width, words, prefix):
    inner = "and" if rule == "or" else "or"
    args = f"u{width} {width} bit_{rule} bit_{inner} " + " ".join(map(str, (*prefix, *words)))
    return f"""
pub {label} : Complete {args}
{label} = guarded {args}
    (refl, refl, refl, refl, refl, refl, refl, refl, refl) cpu-{rule}{width}
"""


def main(path, obj, prefix_obj, exe, candidate=None):
    cases = list(entries(obj, prefix_obj))
    source = (HERE/"src/Lib.antt").read_text()
    for rule, width, words, prefix in cases:
        source += native(f"cpu-{rule}{width}", rule, width, words)
        source += guard(f"entry-{rule}{width}", rule, width, words, prefix)
    extra = witnesses(path, candidate) if path else ""
    mutations = {}
    if exe:
        from linked import linked
        imports, loaded, proofs, mutations = linked(exe, cases, obj)
        source = imports + source + proofs
    project = json.loads((HERE/"antt-project.json").read_text())
    project["mounts"] = {k: str((HERE/v).resolve()) for k,v in project["mounts"].items()}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"antt-project.json").write_text(json.dumps(project))
        (root/"src").mkdir()
        (root/"src/Adapter.antt").write_text((HERE/"src/Adapter.antt").read_text())
        (root/"src/Entry.antt").write_text((HERE/"src/Entry.antt").read_text())
        (root/"src/Caller.antt").write_text((HERE/"src/Caller.antt").read_text())
        (root/"src/Spill.antt").write_text((HERE/"src/Spill.antt").read_text())
        if exe:
            (root/"src/Loaded.antt").write_text(loaded)
        lib = root/"src/Lib.antt"
        cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-cache", "--no-advice", lib]
        lib.write_text(source + extra)
        subprocess.run(cmd, check=True, timeout=1200 if exe else 300)
        for i, mask in enumerate((1 << 31, 1, 1 << 16, 32, 1 << 15, 32)):
            rule, width, words, _ = cases[i % 4]
            changed = list(words)
            changed[i] ^= mask
            name = f"wrong-word-{i}"
            mutations[name] = native(name, rule, width, changed)
        for i, mask in enumerate((4, 4, 32, 32, 1024, 1 << 16, 1, 1, 32, 32)):
            rule, width, words, prefix = cases[i % 4]
            changed = list(prefix)
            changed[i] ^= mask
            name = f"wrong-entry-{i}"
            mutations[name] = guard(name, rule, width, words, changed)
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
            for name, start, end, old, replacement in [
                ("compact-operand", "compact-and32", "trim-and32", "copy 1", "copy 0"),
                ("compact-type", "compact-and32", "trim-and32",
                 "variables = ((Ty.int u32)", "variables = ((Ty.int u64)"),
                ("trim-declaration", "compact-and32", "trim-and32",
                 "variables = ((Ty.int u32) ∷ (Ty.int u32) ∷ [])",
                 "variables = ((Ty.int u32) ∷ [])"),
                ("ordered-temp", "ordered-and32", "compact-or32",
                 "assign 2 (binary bit_or", "assign 3 (binary bit_or"),
                ("ordered-return", "ordered-and32", "compact-or32",
                 "return (copy 3)", "return (copy 2)"),
            ]:
                item = extra[extra.index("pub " + start):extra.index("pub " + end)]
                if old not in item:
                    raise ValueError(old)
                if start.startswith("ordered-"):
                    item = item.split("\n" + start + " decls")[0].replace(start, name)
                    mutations[name] = item.replace(old, replacement, 1) + f"\n{name} = {start}\n"
                else:
                    mutations[name] = item.replace(start, name).replace(old, replacement, 1)
        imports = "from RattleLanguage.Syntax use Statement\n" if extra else ""
        lib.write_text(imports + source + extra + "\n".join(mutations.values()))
        p = subprocess.run(cmd, text=True, capture_output=True, timeout=1200 if exe else 300)
        log = p.stdout + p.stderr
        errors = [line for line in log.splitlines() if "TypeMismatch:" in line]
        missing = [k for k in mutations if not any(f"in `{k}`" in line for line in errors)]
        if p.returncode != 1 or missing:
            raise ValueError((missing, log[:900]))
        print(f"Rejected {len(mutations)} proof mutations, checked {4 if path else 0} packed rewrites")
        if path:
            print("Checked four compact rewrites, four trims and four O3 local reorderings")
        if exe:
            print("Checked 64 BLs, 258 continuation words, 53 adapter words and 7 main prologue words in the signed executable")
        origin = "Mach-O" if obj or prefix_obj else "model"
        print(f"Checked four {origin} stack guards and", "Mach-O" if obj else "model", "tails")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mir", type=Path)
    parser.add_argument("--candidate", type=Path, help="check exact rewritten MIR bytes against --mir")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--prefix-object", type=Path, help="Check old guard bytes with modeled tails")
    group.add_argument("--object", type=Path, help="M6 native Mach-O with app::keep_* bodies")
    parser.add_argument("--executable", type=Path, help="Signed linked image for --object")
    args = parser.parse_args()
    if args.executable and not args.object:
        parser.error("--executable requires --object")
    if args.candidate and not args.mir:
        parser.error("--candidate requires --mir")
    main(args.mir, args.object, args.prefix_object, args.executable, args.candidate)
