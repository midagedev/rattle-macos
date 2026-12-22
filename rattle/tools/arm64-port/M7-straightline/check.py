# SPDX-License-Identifier: Apache-2.0
"""Certify native O3 leaves without calls or heap memory against their MIR."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import functools
import importlib.util
import itertools
import json
import math
import os
from pathlib import Path
import random
import re
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
sys.path[:0] = [str(here), *(str(here.parent/name) for name in ("M6-reuse", "M7-writes", "M7-mir-step"))]
from mir import functions
from boundary import item_id
from measure import section
from heads import ALL, BITS, ROOM, Stop, guess, number, source

spec = importlib.util.spec_from_file_location("tidy", here.parent/"M6-tidy/check.py")
tidy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tidy)
RUNTIME = here.parents[2]/"compiler/backend/runtime/darwin"
EPILOGUE = [0x910003BF, 0xA8C17BFD, 0xD65F03C0]
OPS = {"BitAnd": "and", "BitOr": "or", "BitXor": "xor", "Add": "add", "Sub": "sub", "Mul": "mul"}
# Gt and Ge are Lt and Le with the operands swapped.
ORDERS = {"Eq": ("eq", "false"), "Ne": ("ne", "false"), "Lt": ("lt", "false"),
          "Le": ("le", "false"), "Gt": ("lt", "true"), "Ge": ("le", "true")}
MOVED = {"Shl": "false", "Shr": "true"}
PARTED = {"Div": "false", "Rem": "true"}
CASTS = {"Cast": "cast", "TruncatingCast": "chop"}
SYNTAX = {"BitAnd": "bit_and", "BitOr": "bit_or", "BitXor": "bit_xor", **{x: f"BinaryOp.{x.lower()}" for x in ORDERS},
          **{x: f"(BinaryOp.{x.lower()} strict)" for x in ("Add", "Sub", "Mul", "Shl", "Shr", "Div", "Rem")}}
SORTS = {"U8": "byte", "U16": "half", "U32": "long", "U64": "quad", **{f"I{n}": f"i{n}" for n in (8, 16, 32, 64)}}
SCALARS = {**{x: f"(natural false {x})" for x in ("flag", "byte", "half", "long", "quad")},
           "size": "(natural true quad)", "isize": "(signed true w64)",
           **{f"i{n}": f"(signed false w{n})" for n in (8, 16, 32, 64)}}
HEAD = """-- SPDX-License-Identifier: Apache-2.0
from Prim.Native.Nat use ℕ
from native.List use get_or
from std.Bool use true, false
from std.List use List, [], ◌∷◌
from std.Path use ◌≡◌, refl
from RattleLanguage.Syntax use Ty, u8, u16, u32, u64, i8, i16, i32, i64, Function, Statement, skip, assign, return,
    unary, binary, operand, truncating_cast, copy, strict, bit_and, bit_or, bit_xor, BinaryOp, UnaryOp, Rvalue,
    Operand, ◌⨾◌
from A64Straight.Term use Op, and, or, xor, add, sub, mul, eq, ne, lt, le, input, lit, node
from A64Straight.Sorts use flag, byte, half, long, quad
from A64Straight.Signed use w8, w16, w32, w64
from A64Straight.Scalars use Scalar, natural, signed, mask
from A64Straight.Mir use Step, move, compute, compare, shift, divide, invert, negate, cast, chop, local, constant,
    lifted, unset, holds
from A64Straight.Source use Code, done, step, branch, block, loop, exit, ret, eval, gave
from A64Straight.Control use Action
from A64Straight.Actions use actions, found
from A64Straight.Cut use Heads, Head, nowhere
from A64Straight.Whole use Certified, certify, leaf, Complete, complete
"""


class Unsupported(ValueError):
    pass


def ty(t):
    if t[1] == "Int" and t[2][1] in SORTS:
        return f"(Ty.int {t[2][1].lower()})"
    names = {"NonNull": "Ty.non_null", "Usize": "Ty.usize", "Isize": "Ty.isize", "Unit": "Ty.unit",
             "RawPointer": "Ty.raw_pointer", "Bool": "Ty.bool"}
    if t[1] not in names:
        raise Unsupported(f"type {t[1]}")
    return names[t[1]]


def listed(items):
    return "[ " + ", ".join(items) + " ]" if items else "[]"


def sort(t):
    if t[1] in ("Bool", "Usize", "Isize"):
        return {"Bool": "flag", "Usize": "size", "Isize": "isize"}[t[1]]
    if t[1] == "Int" and t[2][1] in SORTS:
        return SORTS[t[2][1]]
    raise Unsupported(f"type {t[-1][1] if t[1] == 'Int' else t[1]}")


def argument(node):
    if node[:2] == ("Operand", "Copy"):
        return f"(local {node[2][1]})", f"(copy {node[2][1]})"
    if node[:2] == ("Operand", "Constant") and node[3][0] == "u64":
        own, n = sort(node[2]), node[3][1]
        register = number(own, n) & ALL if own != "flag" else n
        return f"(constant {register})", f"(Operand.constant {ty(node[2])} {node[3][1]})"
    raise Unsupported(f"operand {node[1]}")


def translate(fn):
    """The function as nested statements that render as proof terms."""
    if fn[2] != ("Generics", "Generics", ("u32", 0), ("*Term",)) or fn[6] != ("Entry", "Start"):
        raise Unsupported("generic or resumed function")
    takes, back = [sort(t) for t in fn[3][1:]], sort(fn[4])
    types = [*fn[3][1:], *fn[5][1:]]
    if len(takes) > 6:
        raise Unsupported("more than six arguments")
    loops = itertools.count()

    def typed(node):
        return sort(types[node[2][1]] if node[1] == "Copy" else node[2])

    def one(s):
        if s[1] == "Block":
            return "block", many(s[2])
        if s[1] == "Loop":
            return "loop", next(loops), many(s[2])
        if s[1] == "Exit":
            return "exit", s[2][1]
        if s[1] == "Return":
            return "ret", argument(s[2])
        if s[1] == "Cond":
            if s[2][:2] != ("Operand", "Copy"):
                raise Unsupported("condition")
            return "branch", s[2][2][1], many(s[3]), many(s[4])
        if s[1] != "Assign" or s[2][0] != "Local":
            raise Unsupported(f"statement {s[1]}")
        d, value = s[2][1], s[3]
        if value[1] == "Operand":
            return "step", "Move", (sort(types[d]),), d, (argument(value[2]),)
        if value[1] in CASTS:
            return "step", value[1], (sort(value[2]), sort(value[3])), d, (argument(value[4]),)
        if value[1] == "Unary" and value[2][1] in ("Not", "Neg"):
            return "step", value[2][1], (sort(value[3]),), d, (argument(value[4]),)
        if value[1] != "Binary":
            raise Unsupported(f"value {value[1]}")
        name = value[2][1]
        if name not in SYNTAX:
            raise Unsupported(f"operator {name}")
        if len(value[2]) == 3 and value[2][2] != ("Mode", "Strict"):
            raise Unsupported("arithmetic mode")
        own = sort(value[3]), *((typed(value[5]),) if name in MOVED else ())
        return "step", name, own, d, (argument(value[4]), argument(value[5]))

    def many(body):
        return [one(s) for s in body[1:]]

    code = many(fn[7])
    kinds = []
    for t in types:
        try:
            kinds.append(sort(t))
        except Unsupported:
            kinds.append(None)
    code, heads = alive(code, kinds)
    return {"heads": heads, "loops": next(loops), "takes": takes, "back": back, "n": len(takes), "code": code,
            "kinds": kinds, "vars": [ty(t) for t in fn[5][1:]], "params": [ty(t) for t in fn[3][1:]],
            "own": ty(fn[4])}


def alive(code, kinds):
    """The code with what is live after each block and at each loop's head."""
    heads = {}

    def used(a):
        kind, v = a[0][1:-1].split()
        return {int(v)} if kind == "local" else set()

    def before(code, live, exits):
        code = list(code)
        for i in reversed(range(len(code))):
            s = code[i]
            if s[0] == "ret":
                live = used(s[1])
            elif s[0] == "exit":
                live = exits[s[1]]
            elif s[0] == "step":
                live = (live - {s[3]}).union(*map(used, s[4]))
            elif s[0] == "branch":
                one, a = before(s[2], live, exits)
                two, b = before(s[3], live, exits)
                code[i], live = (*s[:2], one, two), a | b | {s[1]}
            elif s[0] == "block":
                inside, live2 = before(s[1], live, [live, *exits])
                code[i], live = ("block", inside, listing(live)), live2
            else:
                head = set()
                while True:
                    inside, more = before(s[2], head, [head, *exits])
                    if more <= head:
                        break
                    head |= more
                heads[s[1]] = sorted(head)
                code[i], live = ("loop", s[1], inside, listing(head)), head
        return code, live

    def listing(live):
        return listed([f"holds {SCALARS[kinds[j]]}" if j in live else "unset" for j in range(max(live, default=-1) + 1)])

    return before(code, set(), [])[0], heads


def walk(code, path=()):
    """Every statement, with the way to it."""
    for i, s in enumerate(code):
        yield (*path, i), s
        if s[0] == "block":
            yield from walk(s[1], (*path, i, 1))
        if s[0] == "loop":
            yield from walk(s[2], (*path, i, 2))
        if s[0] == "branch":
            yield from walk(s[2], (*path, i, 2))
            yield from walk(s[3], (*path, i, 3))


def replaced(code, path, new):
    code = list(code)
    if len(path) == 1:
        code[path[0]] = new
    else:
        s = list(code[path[0]])
        s[path[1]] = replaced(s[path[1]], path[2:], new)
        code[path[0]] = tuple(s)
    return code


def modelled(name, own, d, a):
    """One step as the model writes it."""
    left, right = a[0][0], a[-1][0]
    s = " ".join(SCALARS[x] for x in own)
    if name == "Move":
        return f"move {s} {d} {left}"
    if name in OPS:
        return f"compute {s} {OPS[name]} {d} {left} {right}"
    if name in ORDERS:
        return f"compare {s} {' '.join(ORDERS[name])} {d} {left} {right}"
    if name in MOVED:
        return f"shift {s} {MOVED[name]} {d} {left} {right}"
    if name in PARTED:
        return f"divide {s} {PARTED[name]} {d} {left} {right}"
    return f"{ {'Not': 'invert', 'Neg': 'negate', **CASTS}[name] } {s} {d} {left}"


TYPES = {"flag": "Ty.bool", "size": "Ty.usize", "isize": "Ty.isize",
         **{to: f"(Ty.int {at.lower()})" for at, to in SORTS.items()}}


def written(name, own, a):
    """The same step in Rattle's syntax."""
    first = TYPES[own[0]]
    if name == "Move":
        return f"operand {a[0][1]}"
    if name in ("Not", "Neg"):
        return f"unary UnaryOp.{name.lower()} {first} {a[0][1]}"
    if name in CASTS:
        return f"{'Rvalue.cast' if name == 'Cast' else 'truncating_cast'} {first} {TYPES[own[1]]} {a[0][1]}"
    return f"binary {SYNTAX[name]} {first} {a[0][1]} {a[1][1]}"


def render(code):
    """The model's code, Rattle's syntax and the shapes of the two proofs."""
    model, syntax, typing, linked = "done", "skip", "tt", "tt"
    for s in reversed(code):
        if s[0] in ("ret", "exit", "loop"):
            if model != "done":
                raise Unsupported(f"code after {s[0]}")
            if s[0] == "ret":
                model, syntax = f"(ret {s[1][0]})", f"(return {s[1][1]} ⨾ skip)"
            elif s[0] == "exit":
                model, syntax = f"(exit {s[1]})", f"(Statement.exit {s[1]} ⨾ skip)"
            else:
                inside = render(s[2])
                model, syntax = f"(loop {s[1]} {s[3]} {inside[0]})", f"(Statement.loop {inside[1]} ⨾ skip)"
                typing, linked = inside[2], f"(refl, refl, {inside[3]})"
            continue
        if s[0] == "block":
            inside = render(s[1])
            model = f"(block {s[2]} {inside[0]} {model})"
            syntax = f"(Statement.block {inside[1]} ⨾ {syntax})"
            typing, linked = f"({inside[2]}, {typing})", f"({inside[3]}, {linked})"
            continue
        if s[0] == "branch":
            yes, no = render(s[2]), render(s[3])
            model = f"(branch {s[1]} {yes[0]} {no[0]} {model})"
            syntax = f"(Statement.cond (copy {s[1]}) {yes[1]} {no[1]} ⨾ {syntax})"
            typing, linked = f"({yes[2]}, {no[2]}, {typing})", f"({yes[3]}, {no[3]}, {linked})"
            continue
        name, own, d, a = s[1:]
        model = f"(step ({modelled(name, own, d, a)}) {model})"
        syntax, typing = f"(assign {d} ({written(name, own, a)}) ⨾ {syntax})", f"(refl, {typing})"
    return model, syntax, typing, linked


def linked(path):
    """Words of every framed function of a thin Mach-O object, with its trap."""
    data = path.read_bytes()
    text = section(data)
    names = re.findall(r"^([0-9a-f]+) [Tt] (.+)$",
                       subprocess.check_output(["nm", "-n", path], text=True), re.M)
    uses = Counter(name for _, name in names)
    # An ambiguous name still ends the function before it.
    starts = sorted({*(int(address, 16) for address, _ in names), len(text)})
    where = {name: int(address, 16) for address, name in names if uses[name] == 1}
    trap = where["_overflow"]
    code = {}
    for name, start in where.items():
        if start >= len(text):
            continue
        end = starts[starts.index(start) + 1]
        words = list(struct.unpack_from(f"<{(end - start) // 4}I", text, start))
        while words and words[-1] == 0:  # padding
            words.pop()
        if len(words) > 10 and words[-3:] == EPILOGUE:
            code[name] = start, words
    return trap, struct.unpack_from("<I", text, trap)[0], code


def sample(f):
    """A call that returns, so that the theorem says something. None if the
    tries all overflow or run for long, which some mutants do."""
    for args in ([9, 5, 3, 7, 2, 1], [3, 5, 9, 1, 2, 7], [0] * 6, [1] * 6, [64] * 6):
        args = [a % 2 ** BITS[t] for a, t in zip(args, f["takes"])]
        try:
            return args, source(f, args, 400)[1]
        except (Stop, KeyError):
            pass


def describe(lift):
    return "".join(f", X {what}" for what, used in zip(("arithmetic", "logic", "casts"), lift or ()) if used)


def certificate(label, f, start, trap, trap_word, words, lift=(False,) * 3):
    push, fp, sub, compare, branch, jump, install, *body = words
    slots = sub // 1024 % 4096 // 8
    flag = "(lifted {} {} {})".format(*(str(x).lower() for x in lift))
    takes, back = listed([SCALARS[s] for s in f["takes"]]), SCALARS[f["back"]]
    model, syntax, typing, linked = render(f["code"])
    stops, heads = f["cuts"]
    seated = [f"record {{ seats = {listed(list(map(str, seats)))}; holds = "
              + listed([f"record {{ local = {j}; term = mask {SCALARS[term]} (input {i}) }}"
                        for j, term, i in holds]) + " }" for seats, holds in heads]
    found = sample(f)
    example = "" if found is None else f"""
pub sample-{label} : eval {flag} 70 code-{label} (λ j. get_or {listed(list(map(str, found[0])))} j 0) ≡ gave {found[1]}
sample-{label} = refl
"""
    head = f"{flag} {takes} {back} {slots} vars-{label} code-{label}"
    frame = [push, fp, sub, compare, branch, jump, install, trap_word]
    return f"""
abbrev pub vars-{label} : List Ty
vars-{label} = {listed(f["vars"])}

abbrev pub code-{label} : Code
code-{label} = {model}

-- The checked theorem speaks about exactly this Rattle function.
abbrev pub image-{label} : Function
image-{label} = record {{
    generics = record {{ parameter_count = 0; terms = [] }};
    parameters = {listed(f["params"])}; result = {f["own"]}; variables = vars-{label};
    body = {syntax} }}

pub same-{label} : image-{label} ≡
    leaf {takes} {back} (record {{ parameter_count = 0; terms = [] }}) vars-{label} code-{label}
same-{label} = refl

abbrev pub words-{label} : List ℕ
words-{label} = {listed(list(map(str, body)))}

abbrev pub machine-{label} : List Action
machine-{label} = found (actions words-{label})

abbrev pub heads-{label} : Heads
heads-{label} h = get_or {listed(seated)} h nowhere

pub body-{label} : Certified {head} machine-{label}
body-{label} = certify {flag} {takes} {back} heads-{label} {slots} vars-{label} code-{label}
    {listed(list(map(str, stops)))} words-{label} machine-{label} refl (refl, {typing}) (refl, refl, {linked})

pub whole-{label} : Complete {head} {start} {trap} {sub} {branch} {jump} {len(body)} machine-{label}
whole-{label} = complete {head} {start} {trap} {" ".join(map(str, frame))} {len(body)} machine-{label}
    omega omega ({", ".join(["refl"] * 10)}) body-{label}
{example}"""


def project(work):
    config = json.loads((here/"antt-project.json").read_text())
    mounts = {k: str((here/v).resolve()) for k, v in config["mounts"].items()}
    mounts["A64Straight"] = str(here)
    (work/"src").mkdir(parents=True)
    (work/"antt-project.json").write_text(json.dumps(
        {"name": "Leaves", "mounts": mounts, "native-extensions": config["native-extensions"]}))


def antt(work, source, fresh=False):
    (work/"src/Lib.antt").write_text(source)
    done = subprocess.run([os.environ["ANTT"], "check", "-j", "1", "--no-advice",
                           *(["--no-cache"] if fresh else []), "src/Lib.antt"],
                          cwd=work, text=True, capture_output=True, timeout=600)
    return done.returncode, done.stdout + done.stderr


def quot(a, b):
    """Rattle rounds toward zero."""
    return abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)


def fixture(work, dev):
    source = (here/"leaves.rt").read_text()
    heads = [(*head, "leaf") for head in
             re.findall(r"^fn (\w+)\(([^)]*)\) -> u(\d+) \{ (.*) \}$", source, re.M)]
    for kind, file in (("branch", "branches.rt"), ("loop", "loops.rt"), ("type", "types.rt"), ("type", "signed.rt")):
        more = (here/file).read_text()
        heads += [(name, params, width, expr, kind) for expr, name, params, width in
                  re.findall(r"^// (.*)\nfn (\w+)\(([^)]*)\) -> (\w+)", more, re.M)]
        source += more
    rng = random.Random(7)
    calls = []
    for i, (name, params, width, expr, kind) in enumerate(heads):
        names, back = re.findall(r"(\w+):", params), width
        width = int(re.sub(r"\D", "", width) or 64)
        done = tries = 0
        while done < 24:
            values = [rng.getrandbits(rng.choice([4, 13, max(width // 2 - 2, 1), width])) for _ in names]
            if kind == "loop":
                values = [rng.randrange(40) for _ in names]
            if kind == "branch" and done % 4 == 0:
                values[1] = values[0]
            if kind == "type":
                small = done % 3 or "while" in source.split(f"fn {name}(")[1].split("\nfn ")[0]
                values = []
                for t in re.findall(r": (\w+)", params):
                    bits = 1 if t == "bool" else int(re.sub(r"\D", "", t) or 64)
                    v = rng.getrandbits(min(rng.choice([1, 3, 7]), bits) if small else bits)
                    if t[0] == "i":
                        v = v - (1 << bits - 1) if not small else -v if rng.random() < .5 and bits else v
                        v = max(-1 << bits - 1, min(v, (1 << bits - 1) - 1))
                    values.append(v)
            env = dict(zip(names, values))
            result = eval(expr, {"functools": functools, "itertools": itertools, "math": math, "quot": quot, **env})
            if kind == "type":
                if back != "bool" and result is not None:
                    bits = int(re.sub(r"\D", "", back) or 64)
                    if not (-1 << bits - 1 <= result < 1 << bits - 1 if back[0] == "i" else 0 <= result < 1 << bits):
                        result = None
                tries += 1
                if result is None:
                    done += tries > 200
                    continue
                typed = [str(v) if t != "bool" else str(bool(v)).lower() for v, t in
                         zip(values, re.findall(r": (\w+)", params))]
                result = str(bool(result)).lower() if back == "bool" else result
                calls.append(f"    if {name}({', '.join(typed)}) != {result} {{ return {i+1}; }}")
                done += 1
                continue
            # Stay inside the strict range of every subterm.
            if kind == "leaf" and re.search(r"[-+*]", expr) and (max(values) >= 1 << (width // 2 - 2) or
                    ("-" in expr and env["x"] < env["y"])):
                continue
            calls.append(f"    if {name}({', '.join(map(str, values))}) != {result} {{ return {i+1}; }}")
            done += 1
    text = re.sub(r"^fn ", "#[inline(never)]\nfn ", source, flags=re.M)
    path = work/"app.rt"
    path.write_text(text + "\nfn main() -> u8 {\n" + "\n".join(calls) + "\n    42\n}\n")
    compiler = os.environ["RATTLE_BIN"]
    common = ["--threads", "2", "--target", "aarch64-macos", "--crate-name", "app", "--output"]
    subprocess.run([compiler, "mir", *common, work/"app.mir", path], check=True, timeout=180)
    obj = work/"native.o"
    level = [f"app={path}"] if dev else ["-O3", "--whole-program", f"app={path}"]
    subprocess.run([compiler, "build", "--unproved", *common, obj, *level],
                   check=True, timeout=180, stdout=subprocess.DEVNULL)
    exe = work/"native"
    subprocess.run(["cc", "-arch", "arm64", obj, RUNTIME/"shim.c", RUNTIME/"threads.c", "-o", exe], check=True)
    if subprocess.run([exe], timeout=30).returncode != 42:
        raise ValueError("native code disagrees with the reference")
    print(f"{len(calls)} calls agree with the reference")
    return work/"app.mir", obj


SWAP = {"BitAnd": "BitOr", "BitOr": "BitAnd", "BitXor": "BitAnd", "Add": "Sub", "Sub": "Add", "Mul": "Add",
        "Shl": "Shr", "Shr": "Shl", "Div": "Rem", "Rem": "Div", "Not": "Move", "Neg": "Not",
        "Eq": "Ne", "Ne": "Eq", "Lt": "Le", "Le": "Lt", "Gt": "Ge", "Ge": "Gt"}


def mutations(rng, f, words):
    """One changed word in the body, one in the frame, or one MIR statement."""
    body = range(7, len(words))
    for _ in range(4):
        bad = list(words)
        bad[rng.choice(body)] ^= 1 << rng.choice([0, 1, 5, 6, 10, 16, 17, 21, 29, 30, 31])
        yield "body", f, bad
    for i in (1, 2, 3, 4, 6):
        bad = list(words)
        bad[i] ^= 1 << 5
        yield "frame", f, bad
    for path, s in walk(f["code"]):
        if s[0] == "step" and s[1] in SWAP:
            new = ("step", SWAP[s[1]], *s[2:])
        elif s[0] == "branch" and s[2] != s[3]:
            new = (s[0], s[1], s[3], s[2])
        elif s[0] == "exit":
            new = ("exit", s[1] - 1 if s[1] else 1)
        else:
            continue
        yield "mir", {**f, "code": replaced(f["code"], path, new)}, words


def callable_leaf(words, f):
    """The body in a plain C frame. Booleans arrive as 0 or 1, and X0 gets
    the part of X6 that holds the result."""
    area = words[2] // 1024 % 4096
    flags = [0x92400000 | j << 5 | j for j, s in enumerate(f["takes"]) if s == "flag"]
    return [*flags, 0xA9BF7BFD, 0x94000004, 0xD34000C0 | ROOM[f["back"]] - 1 << 10, 0xA8C17BFD, 0xD65F03C0,
            0xA9BF7BFD, 0x910003FD, 0xD10003FF + 1024 * area, *words[7:]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mir", type=Path)
    parser.add_argument("--object", type=Path)
    parser.add_argument("--dev", action="store_true", help="build the fixtures without -O3")
    parser.add_argument("--all", action="store_true", help="fail if any fixture leaf is refused")
    args = parser.parse_args()
    if bool(args.mir) != bool(args.object):
        parser.error("--mir and --object go together")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        mir, obj = (args.mir, args.object) if args.mir else fixture(work, args.dev)
        trap, trap_word, code = linked(obj)
        ready, refused = [], Counter()
        for key, name, raw, fn in functions(mir):
            # A development build has an info word before each function, and
            # only the thunk symbol names the code.
            if name.endswith("::main") or not (name in code or name + ".thunk" in code):
                continue
            if key != item_id(name.encode()):
                raise ValueError(name)
            try:
                f, (start, words) = translate(fn), code.get(name + ".thunk", code.get(name))
                f["readings"] = [guess(f, words[7:], low) for low in (False, True)]
                ready.append((name, f, start, words))
            except ValueError as reason:
                refused[str(reason)] += 1
                print(f"skipped {name}: {reason}")
        checks = work/"proof"
        project(checks)
        jobs = []
        for i, (name, f, start, words) in enumerate(ready):
            jobs.append((name, f, start, words, i))

        def prove(job):
            name, f, start, words, i = job
            if sample(f) is None:
                raise ValueError(f"no call of {name} returns")
            own = work/f"leaf{i}"
            project(own)
            cuts = f["readings"][:1 if f["readings"][0] == f["readings"][1] else 2]
            # A certificate for one of these readings is enough. Arithmetic on
            # X registers only differs for narrow sorts.
            narrow = (False,) if {BITS[s] for s in f["kinds"] if s} <= {64} else (False, True)
            for casts, orders, sums, f["cuts"] in itertools.product(narrow, narrow, narrow, cuts):
                status, output = antt(own, HEAD + certificate("it", f, start, trap, trap_word, words, (sums, orders, casts)))
                if status == 0:
                    return (sums, orders, casts), ""
            return None, output

        def attempt(group):
            """The mutants of one leaf that AnTT accepts."""
            own = work/f"mutants{group[0][0]}"
            project(own)
            text = HEAD + "".join(certificate(f"m{i}", f, start, trap, trap_word, words, lift)
                                  for i, _, f, start, words, lift in group)
            _, output = antt(own, text)
            named = set(map(int, re.findall(r"TypeMismatch: in `(?:body|whole|same)-m(\d+)`", output)))
            good = []
            # Only a named mismatch counts as a refusal. Prove the others alone.
            for job in group:
                if job[0] in named:
                    continue
                i, _, f, start, words, lift = job
                status, output = antt(own, HEAD + certificate("it", f, start, trap, trap_word, words, lift))
                if status == 0:
                    good.append(i)
                elif "TypeMismatch" not in output:
                    raise ValueError(output[:2000])
            return good

        # The certificates trust the cache for the library, so check all of
        # it without one beside them. Both have to pass.
        library = subprocess.Popen([os.environ["ANTT"], "check", "-j", "1", "--no-cache", "src"],
                                   cwd=here, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        certified = []
        with ThreadPoolExecutor(2) as pool:
            for job, (lift, output) in zip(jobs, pool.map(prove, jobs)):
                name, f, start, words, i = job
                print(f"{'certified' if lift is not None else 'REFUSED  '} {name} "
                      f"({len(words) - 7} words after the entry{describe(lift)})")
                if lift is None:
                    refused["proof"] += 1
                    if "-v" in os.environ.get("CHECK", ""):
                        print("\n".join(l for l in output.splitlines() if "warning" not in l)[:1500])
                else:
                    certified.append((job, lift))
        mutants, originals, groups = [], [], []
        rng = random.Random(22)
        for (name, f, start, words, _), lift in certified:
            first = len(mutants)
            for kind, g, bad in mutations(rng, f, words):
                mutants.append((len(mutants), kind, g, start, bad, lift))
                originals.append(words)
            groups.append(mutants[first:])
        with ThreadPoolExecutor(2) as pool:
            alive = [(mutants[i], originals[i]) for good in pool.map(attempt, groups) for i in good]
        if any(job[1] != "body" for job, _ in alive):
            raise ValueError([job[1] for job, _ in alive])
        # A changed body may still compute the same function. Ask the CPU.
        # The decoder accepted these words, so none touches memory.
        for small in (False, True):
            pairs = [(job, words) for job, words in alive if bool(job[2]["loops"]) == small]
            if pairs and tidy.compare(work, [callable_leaf(words, job[2]) for job, words in pairs],
                                      [callable_leaf(job[4], job[2]) for job, _ in pairs], small) is not None:
                raise ValueError("certified a body that computes something else")
        print(f"{len(mutants) - len(alive)} of {len(mutants)} mutants refused, "
              f"{len(alive)} harmless ones agree on the CPU")
        output, _ = library.communicate(timeout=900)
        if library.returncode or "0 not" not in output:
            raise ValueError(output[-3000:])
        print("Library accepted without cache")
        print(f"{len(certified)} of {len(ready)} leaves certified, {sum(refused.values())} refused")
        if not certified or (args.all and (refused or len(certified) != len(ready))):
            raise SystemExit("some leaves have no certificate")


if __name__ == "__main__":
    main()
