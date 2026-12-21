# SPDX-License-Identifier: Apache-2.0
"""Use an AST index as a hint, then guard the entire packed MIR before rewriting."""
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile

here = Path(__file__).resolve().parent
sys.path[:0] = [str(here.parent/name) for name in ("M6-ast", "M6-reuse", "M6-patch")]
from measure import bodies
from mir import functions, encode
from leaf_patch import compile_mir, splice

RULES = {"and": ("BitOr", "BitAnd"), "or": ("BitAnd", "BitOr")}


def fingerprint(rows):
    slots = {}
    pattern = [(f, t, slots.setdefault(raw, len(slots)) if (f, t) == (0, 0)
                else raw.hex(), count) for f, t, raw, count in rows]
    return hashlib.sha256(json.dumps(pattern).encode()).hexdigest()[:32]


def copy(i):
    return ("Operand", "Copy", ("Local", i))


def matches(fn, operators):
    ty = fn[4]
    if ty not in [("Ty", "Int", ("IntTy", size)) for size in ("U32", "U64")]:
        return None
    prefix = ("Function", "Function", ("Generics", "Generics", ("u32", 0), ("*Term",)),
              ("*Ty", ty, ty), ty)
    trailing = (("Ty", "NonNull"), ("Ty", "NonNull"), ("Ty", "Usize"),
                ("Ty", "Int", ("IntTy", "U32")), ("Ty", "Unit"), ("Ty", "RawPointer"),
                ("Ty", "NonNull"), ("Ty", "NonNull"))
    entry = ("Entry", "Start")
    ret = ("Statement", "Return", copy(2))

    def assign(i, op, rhs):
        return ("Statement", "Assign", ("Local", i),
                ("Rvalue", "Binary", ("BinaryOp", op), ty, copy(0), copy(rhs)))

    inner, outer = operators
    expected = ("Body", assign(3, inner, 1), assign(2, outer, 3), ret)
    if fn != (*prefix, ("*Ty", ty, ty, *trailing), entry, expected):
        return None
    return prefix, ty, trailing, entry, ret


def rewrite(fn, rule):
    if rule not in RULES:
        return None
    match = matches(fn, RULES[rule])
    if not match:
        return None
    prefix, ty, trailing, entry, ret = match
    body = ("Body", ("Statement", "Assign", ("Local", 2), ("Rvalue", "Operand", copy(0))), ret)
    return (*prefix, ("*Ty", ty, *trailing), entry, body)


def run(probe, work, candidates=None, bic_key=None):
    path = here/"source.rt"
    source = path.read_bytes()
    names = {m.end()-1: m[1].decode() for m in re.finditer(rb"pub fn (\w+)[^{]+\{", source)}
    keys = {names[offset]: fingerprint(rows) for offset, rows, _ in bodies(probe, [path], True)}
    image = compile_mir(work, source)
    parsed = {name.split("::")[-1]: (key, name, raw, fn)
              for key, name, raw, fn in functions(work/"source.mir")}
    if keys.keys() != parsed.keys():
        raise ValueError("source and MIR owners disagree")
    if bic_key is not None:
        hits = [label for name, (_, label, _, fn) in parsed.items()
                if keys[name] == bic_key and matches(fn, ("BitXor", "BitAnd"))]
        if hits != ["source::changed"] or parsed["changed"][3][4][-1][-1] != "U64":
            raise ValueError(("unexpected BIC mapping", hits))
        print(bic_key, "-> source::changed u64 BitXor + BitAnd -> BIC X0,X0,X1 (report only)")
    cache = work/"rules.json"
    if candidates is None:
        candidates = {keys["keep_"+op+"64"]: op for op in RULES}
    cache.write_text(json.dumps(candidates))
    hints = json.loads(cache.read_text())
    updates = {}
    for name, (key, label, raw, fn) in parsed.items():
        result = rewrite(fn, hints.get(keys[name]))
        if name.startswith("keep_"):
            if result is None or encode(result) != parsed["return"+name[-2:]][2]:
                raise ValueError(("wrong rewrite", name))
            updates[key] = ("function", label.encode(), encode(result))
        elif result is not None:
            raise ValueError("unexpected rewrite")
        # Force every unrelated bucket to collide and test wrong-rule lookups.
        for op in RULES:
            if op != hints.get(keys[name]) and rewrite(fn, op) is not None:
                raise ValueError(("unguarded cache hit", name, op))
    if len(updates) != 4 or len(hints) != 2:
        raise ValueError("missing cross-width reuse")
    fn = parsed["keep_and64"][3]
    for altered in [
        (*fn[:-1], (*fn[-1][:-1], ("Statement", "Return", copy(1)))),
        (*fn[:-1], ("Body", fn[-1][1], *fn[-1][1:])),
        (*fn[:4], ("Ty", "Int", ("IntTy", "U32")), *fn[5:]),
        (*fn[:3], ("*Ty", fn[4]), *fn[4:]),
    ]:
        if rewrite(altered, "and") is not None:
            raise ValueError("stale hint bypassed the typed guard")
    candidate = splice(image, updates)
    simple = re.sub(rb"(pub fn keep_\w+\((\w+):[^{}]+\{) [^}]+\}", rb"\1 \2 }", source)
    if candidate != compile_mir(work, simple):
        raise ValueError("optimized image differs from independently lowered identity bodies")
    print(f"Two hints, four typed rewrites, four unchanged functions, {len(image)} -> {len(candidate)} MIR bytes", flush=True)
    return image, candidate


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        run(sys.argv[1], Path(folder))
