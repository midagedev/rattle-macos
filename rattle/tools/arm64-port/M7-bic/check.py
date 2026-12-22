# SPDX-License-Identifier: Apache-2.0
"""Check the exact changed leaf against ARM64 BIC selected by Clang."""
import argparse
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
sys.path[:0] = [str(here.parent/name) for name in ("M6-reuse", "M7-writes")]
from mir import functions
from boundary import item_id
from measure import section
from object_code import witnesses


def fixture(work):
    source = (here.parent/"M6-lookup/source.rt").read_text()
    changed, = re.findall(r"^pub fn changed\(.*$", source, re.M)
    if changed != "pub fn changed(x: u64, y: u64) -> u64 { x & (x ^ y) }":
        raise ValueError("review changed source")
    narrow = changed.replace("changed(", "changed32(").replace("u64", "u32")
    src = work/"source.rt"
    src.write_text(source + "\n" + narrow + "\n")
    image = work/"source.mir"
    subprocess.run([os.environ["RATTLE_BIN"], "mir", "--threads", "1", "--target", "aarch64-macos",
                    "--crate-name", "source", "--output", image, src], check=True, timeout=180)
    data = {}
    for key, name, raw, fn in functions(image):
        if name not in ("source::changed", "source::changed32"):
            continue
        width = 32 if name.endswith("32") else 64
        if width in data or key != item_id(name.encode()):
            raise ValueError(name)
        data[width] = raw, fn

    c = "unsigned changed(unsigned x, unsigned y) { return x & (x ^ y); }"
    if c not in (here.parent/"M6-lookup/clang_hints.py").read_text():
        raise ValueError("review Clang hint")
    wide = c.replace("unsigned", "unsigned long long")
    candidate = c.replace("changed(", "changed32(") + "\n" + wide
    obj = work/"hint.o"
    subprocess.run(["clang", "-arch", "arm64", "-O3", "-x", "c", "-c", "-", "-o", obj],
                   input=candidate, text=True, check=True, timeout=60)
    symbols = subprocess.check_output(["nm", obj], text=True)
    code = section(obj.read_bytes())
    result = {}
    for width, name in [(32, "changed32"), (64, "changed")]:
        address, = re.findall(rf"^([a-fA-F0-9]+) T _{name}$", symbols, re.M)
        word, ret = struct.unpack_from("<II", code, int(address, 16))
        result[width] = (*data[width], word, ret)
    return result


def ty(t):
    if t[:2] == ("Ty", "Int") and t[2] in [("IntTy", "U32"), ("IntTy", "U64")]:
        return f"(Ty.int {t[2][1].lower()})"
    return {("Ty", "NonNull"): "Ty.non_null", ("Ty", "Usize"): "Ty.usize",
            ("Ty", "Unit"): "Ty.unit", ("Ty", "RawPointer"): "Ty.raw_pointer"}[t]


def types(ts):
    if ts[0] != "*Ty":
        raise ValueError(ts)
    return "[ " + ", ".join(map(ty, ts[1:])) + " ]"


def operand(node):
    if node[:2] != ("Operand", "Copy") or node[2][0] != "Local":
        raise ValueError(node)
    return f"(copy {node[2][1]})"


def stmt(s):
    if s[:2] == ("Statement", "Return"):
        return f"return {operand(s[2])}"
    if s[:2] != ("Statement", "Assign") or s[2][0] != "Local" or s[3][:2] != ("Rvalue", "Binary"):
        raise ValueError(s)
    _, _, op, t, lhs, rhs = s[3]
    name = {("BinaryOp", "BitAnd"): "bit_and", ("BinaryOp", "BitXor"): "bit_xor"}[op]
    return f"assign {s[2][1]} (binary {name} {ty(t)} {operand(lhs)} {operand(rhs)})"


def evidence(width, raw, fn, word, ret):
    if (fn[:3] != ("Function", "Function", ("Generics", "Generics", ("u32", 0), ("*Term",))) or
            fn[6] != ("Entry", "Start") or fn[7][0] != "Body"):
        raise ValueError(fn)
    body = " ⨾ ".join([*map(stmt, fn[7][1:]), "skip"])
    t = 2 if width == 32 else 3
    return f"""
abbrev pub image{width} : Function
image{width} = record {{
    generics = record {{ parameter_count = 0; terms = [] }};
    parameters = {types(fn[3])}; result = {ty(fn[4])}; variables = {types(fn[5])};
    body = {body} }}

pub witness{width} :
    ([ {', '.join(map(str, raw))} ] ≡ packed {t}) ×
    (image{width} ≡ original u{width} unused) ×
    Fields {word} {width} × (let end : ℕ = {ret} in end ≡ 0xD65F03C0) × Correct {word} u{width}
witness{width} = (refl, refl, (refl, refl, refl, refl, refl), refl, bic{width})
"""


def match(path, expected):
    selected = [(key, raw, fn) for key, name, raw, fn in functions(path) if name == "source::changed"]
    if len(selected) != 1 or selected[0][:2] != (item_id(b"source::changed"), expected):
        raise ValueError("source::changed differs from the proved BIC input")
    return selected[0][1:]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mir", type=Path, help="require the exact source::changed lookup body")
    parser.add_argument("--object", type=Path, help="check app::changed and app::changed32 in the native object")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        cases = fixture(work)
        if args.mir:
            raw, tree = match(args.mir, cases[64][0])
            cases[64] = raw, tree, *cases[64][2:]
            print("Exact source::changed lookup MIR matched", flush=True)
        project = json.loads((here/"antt-project.json").read_text())
        project["mounts"] = {k: str((here/v).resolve()) for k, v in project["mounts"].items()}
        (work/"antt-project.json").write_text(json.dumps(project))
        path = work/"src/Lib.antt"
        path.parent.mkdir()
        model = (here/"src/Lib.antt").read_text()
        src = model + "".join(evidence(w, *cases[w]) for w in cases)
        mutants = {}
        src += witnesses(args.object, mutants)
        path.write_text(src)
        cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-advice", "src/Lib.antt"]
        subprocess.run(cmd + ["--no-cache"], cwd=work, timeout=180, check=True)
        print("X6 adapter:", args.object or "reference words")
        for w, (raw, fn, word, ret) in cases.items():
            original = evidence(w, raw, fn, word, ret)
            changes = []
            for i in [8, 40, 46, 50, 56, 59]:
                bad = bytearray(raw)
                bad[i] ^= 1
                changes.append(evidence(w, bad, fn, word, ret))
            for bit in (0, 5, 10, 16, 21, 31):
                changes.append(evidence(w, raw, fn, word ^ (1 << bit), ret))
            changes.append(evidence(w, raw, fn, word, ret ^ 1))
            changes.append(original.replace("binary bit_xor", "binary bit_and"))
            for i, bad in enumerate(changes):
                if bad == original or src.count(original) != 1:
                    raise ValueError((w, i))
                label = f"bad-{w}-{i}"
                mutants[label] = bad.replace(f"image{w}", f"input-{w}-{i}").replace(f"witness{w}", label)
            print(f"u{w} MIR ({len(raw)} bytes), BIC 0x{word:08X}")
        ordered = model[model.index("pub ordered-returns :"):].split("\n\n", 1)[0]
        for label, before, after in [
            ("bad-order", "reordered ty bit_and bit_xor", "reordered ty bit_xor bit_and"),
            ("bad-result", "pure (returning out)", "pure (returning x)"),
        ]:
            if ordered.count(before) != 1:
                raise ValueError(label)
            mutants[label] = ordered.replace("ordered-returns", label).replace(before, after)
        path.write_text(src + "\n".join(mutants.values()))
        result = subprocess.run(cmd, cwd=work, text=True, capture_output=True, timeout=120)
        output = result.stdout + result.stderr
        missing = [name for name in mutants if f"in `{name}`" not in output]
        if result.returncode != 1 or missing:
            raise ValueError((missing, output[:500]))
        print(f"Rejected {len(mutants)} MIR and instruction mutations")


if __name__ == "__main__":
    main()
