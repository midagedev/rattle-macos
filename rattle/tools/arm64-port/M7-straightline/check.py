# SPDX-License-Identifier: Apache-2.0
"""Certify straight-line native O3 leaves against their source MIR."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import os
from pathlib import Path
import random
import re
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
sys.path[:0] = [str(here.parent/name) for name in ("M6-reuse", "M7-writes", "M7-mir-step")]
from mir import functions
from boundary import item_id
from measure import section

spec = importlib.util.spec_from_file_location("tidy", here.parent/"M6-tidy/check.py")
tidy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tidy)
RUNTIME = here.parents[2]/"compiler/backend/runtime/darwin"
RET = 0xD65F03C0
OPS = {"BitAnd": "and", "BitOr": "or", "BitXor": "xor", "Add": "add", "Sub": "sub", "Mul": "mul"}
HEAD = """-- SPDX-License-Identifier: Apache-2.0
from Prim.Native.Nat use ℕ
from std.Bool use true, false
from std.List use List, [], ◌∷◌
from std.Path use ◌≡◌, refl
from RattleLanguage.Syntax use Ty, u32, u64, Function, skip, assign, return, binary, operand,
    copy, strict, bit_and, bit_or, bit_xor, BinaryOp, Operand, ◌⨾◌
from A64Straight.Term use Op, and, or, xor, add, sub, mul
from A64Straight.Mir use Step, move, compute, local, constant
from A64Straight.Certify use Certified, certify, leaf
from A64Straight.Frame use Framed, Complete, complete
"""


class Unsupported(ValueError):
    pass


def ty(t):
    if t[1] == "Int" and t[2][1] in ("U32", "U64"):
        return f"(Ty.int {t[2][1].lower()})"
    names = {"NonNull": "Ty.non_null", "Usize": "Ty.usize", "Unit": "Ty.unit",
             "RawPointer": "Ty.raw_pointer", "Bool": "Ty.bool"}
    if t[1] not in names:
        raise Unsupported(f"type {t[1]}")
    return names[t[1]]


def listed(items):
    return "[ " + ", ".join(items) + " ]" if items else "[]"


def argument(node, own):
    if node[:2] == ("Operand", "Copy"):
        return f"(local {node[2][1]})", f"(copy {node[2][1]})"
    if node[:2] == ("Operand", "Constant") and node[2] == own and node[3][0] == "u64":
        return f"(constant {node[3][1]})", f"(Operand.constant {ty(own)} {node[3][1]})"
    raise Unsupported(f"operand {node[1]}")


def translate(fn):
    """The function as a list of steps, and again as Rattle syntax."""
    own = fn[4]
    if fn[2] != ("Generics", "Generics", ("u32", 0), ("*Term",)) or fn[6] != ("Entry", "Start"):
        raise Unsupported("generic or resumed function")
    if own[1] != "Int" or own[2][1] not in ("U32", "U64") or any(t != own for t in fn[3][1:]):
        raise Unsupported("signature")
    steps, syntax = [], []
    *body, last = fn[7][1:]
    for s in body:
        if s[1] != "Assign" or s[2][0] != "Local":
            raise Unsupported(f"statement {s[1]}")
        d, value = s[2][1], s[3]
        if value[1] == "Operand":
            a, x = argument(value[2], own)
            steps.append(f"move {d} {a}")
            syntax.append(f"assign {d} (operand {x})")
            continue
        if value[1] != "Binary" or value[2][1] not in OPS or value[3] != own:
            raise Unsupported(f"value {value[1:3]}")
        name = value[2][1]
        if len(value[2]) == 3 and value[2][2] != ("Mode", "Strict"):
            raise Unsupported("arithmetic mode")
        a, x = argument(value[4], own)
        b, y = argument(value[5], own)
        steps.append(f"compute {OPS[name]} {d} {a} {b}")
        op = {"BitAnd": "bit_and", "BitOr": "bit_or", "BitXor": "bit_xor"}.get(
            name, f"(BinaryOp.{name.lower()} strict)")
        syntax.append(f"assign {d} (binary {op} {ty(own)} {x} {y})")
    if last[1] != "Return" or last[2][:2] != ("Operand", "Copy"):
        raise Unsupported("return")
    r = last[2][2][1]
    syntax += [f"return (copy {r})", "skip"]
    return {"wide": own[2][1] == "U64", "n": len(fn[3]) - 1, "steps": steps, "r": r,
            "vars": [ty(t) for t in fn[5][1:]], "own": ty(own), "syntax": " ⨾ ".join(syntax),
            "arithmetic": any(re.match(r"compute (add|sub|mul)", s) for s in steps)}


def linked(path):
    """Words of every framed leaf of a thin Mach-O object, with its trap."""
    data = path.read_bytes()
    text = section(data)
    names = re.findall(r"^([0-9a-f]+) [Tt] (.+)$",
                       subprocess.check_output(["nm", "-n", path], text=True), re.M)
    where = {}
    for address, name in names:
        if name in where:
            raise ValueError(f"duplicate symbol {name}")
        where[name] = int(address, 16)
    trap = where["_overflow"]
    code = {}
    for name, start in where.items():
        words = []
        for at in range(start, min(len(text), start + 4*4096), 4):
            words.append(struct.unpack_from("<I", text, at)[0])
            if words[-1] == RET:
                break
        if len(words) > 10 and words[-1] == RET:
            code[name] = start, words
    return trap, struct.unpack_from("<I", text, trap)[0], code


def certificate(label, f, start, trap, trap_word, words, lift=False):
    push, fp, sub, compare, branch, jump, install, *body, stack, pop, ret = words
    wide, flag = str(f["wide"]).lower(), str(lift).lower()
    shape = "tt"
    for _ in f["steps"]:
        shape = f"(refl, {shape})"
    head = f"{flag} {wide} {f['n']} vars-{label} steps-{label} {f['r']}"
    frame = [push, fp, sub, compare, branch, jump, install, trap_word, stack, pop, ret]
    return f"""
abbrev pub vars-{label} : List Ty
vars-{label} = {listed(f["vars"])}

abbrev pub steps-{label} : List Step
steps-{label} = {listed(f["steps"])}

-- The checked theorem speaks about exactly this Rattle function.
abbrev pub image-{label} : Function
image-{label} = record {{
    generics = record {{ parameter_count = 0; terms = [] }};
    parameters = {listed([f["own"]] * f["n"])}; result = {f["own"]}; variables = vars-{label};
    body = {f["syntax"]} }}

pub same-{label} : image-{label} ≡
    leaf {wide} {f["n"]} (record {{ parameter_count = 0; terms = [] }}) vars-{label} steps-{label} {f["r"]}
same-{label} = refl

pub body-{label} : Certified {head} {listed(list(map(str, body)))}
body-{label} = certify {head} {listed(list(map(str, body)))} (refl, {shape}) refl

pub whole-{label} : Complete {head} {start} {trap} {sub} {branch} {jump} {ret} {len(body)} body-{label}.0
whole-{label} = complete {head} {start} {trap} {" ".join(map(str, frame))} {len(body)} {listed(list(map(str, body)))}
    omega ({", ".join(["refl"] * 13)}) body-{label}
"""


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


def fixture(work):
    source = (here/"leaves.rt").read_text()
    heads = re.findall(r"^fn (\w+)\(([^)]*)\) -> u(\d+) \{ (.*) \}$", source, re.M)
    rng = random.Random(7)
    calls = []
    for i, (name, params, width, expr) in enumerate(heads):
        names, width = re.findall(r"(\w+):", params), int(width)
        done = 0
        while done < 24:
            values = [rng.getrandbits(rng.choice([4, 13, width // 2 - 2, width])) for _ in names]
            env = dict(zip(names, values))
            result = eval(expr, {}, env)
            # Stay inside the strict range of every subterm.
            if re.search(r"[-+*]", expr) and (max(values) >= 1 << (width // 2 - 2) or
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
    subprocess.run([compiler, "build", "--unproved", *common, obj, "-O3", "--whole-program", f"app={path}"],
                   check=True, timeout=180, stdout=subprocess.DEVNULL)
    exe = work/"native"
    subprocess.run(["cc", "-arch", "arm64", obj, RUNTIME/"shim.c", RUNTIME/"threads.c", "-o", exe], check=True)
    if subprocess.run([exe], timeout=30).returncode != 42:
        raise ValueError("native O3 disagrees with the reference")
    print(f"{len(calls)} calls agree with the reference")
    return work/"app.mir", obj


SWAP = {"and": "or", "or": "and", "xor": "and", "add": "sub", "sub": "add", "mul": "add"}
SYNTAX = {"and": "bit_and", "or": "bit_or", "xor": "bit_xor",
          **{x: f"(BinaryOp.{x} strict)" for x in ("add", "sub", "mul")}}


def mutations(rng, f, words):
    """One changed word in the body, one in the frame, or one MIR operator."""
    body = range(7, len(words) - 3)
    for _ in range(4):
        bad = list(words)
        bad[rng.choice(body)] ^= 1 << rng.choice([0, 1, 5, 6, 10, 16, 17, 21, 29, 30, 31])
        yield "body", f, bad
    for i in (1, 2, 3, 4, 6, len(words) - 3, len(words) - 2):
        bad = list(words)
        bad[i] ^= 1 << 5
        yield "frame", f, bad
    i = next(i for i, step in enumerate(f["steps"]) if step.startswith("compute"))
    op = f["steps"][i].split()[1]
    steps = list(f["steps"])
    steps[i] = steps[i].replace(op, SWAP[op], 1)
    syntax = f["syntax"].split(" ⨾ ")
    syntax[i] = syntax[i].replace(SYNTAX[op], SYNTAX[SWAP[op]], 1)
    yield "mir", {**f, "steps": steps, "syntax": " ⨾ ".join(syntax)}, words


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mir", type=Path)
    parser.add_argument("--object", type=Path)
    parser.add_argument("--all", action="store_true", help="fail if any fixture leaf is refused")
    args = parser.parse_args()
    if bool(args.mir) != bool(args.object):
        parser.error("--mir and --object go together")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        mir, obj = (args.mir, args.object) if args.mir else fixture(work)
        trap, trap_word, code = linked(obj)
        ready, refused = [], Counter()
        for key, name, raw, fn in functions(mir):
            if name.endswith("::main") or name not in code:
                continue
            if key != item_id(name.encode()):
                raise ValueError(name)
            try:
                ready.append((name, translate(fn), *code[name]))
            except Unsupported as reason:
                refused[str(reason)] += 1
                print(f"skipped {name}: {reason}")
        checks = work/"proof"
        project(checks)
        jobs = []
        for i, (name, f, start, words) in enumerate(ready):
            jobs.append((name, f, start, words, i))

        def prove(job):
            name, f, start, words, i = job
            own = work/f"leaf{i}"
            project(own)
            for lift in ([False, True] if f["arithmetic"] and not f["wide"] else [False]):
                status, output = antt(own, HEAD + certificate("it", f, start, trap, trap_word, words, lift))
                if status == 0:
                    return lift, ""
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
                      f"({len(words) - 11} body words{', X arithmetic' if lift else ''})")
                if lift is None:
                    refused["proof"] += 1
                    if "-v" in os.environ.get("CHECK", ""):
                        print(output[:1500])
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
        if alive:
            back = [0xAA0603E0]  # mov x0, x6
            ends = [words[7:-3] + back for _, words in alive]
            news = [job[4][7:-3] + back for job, _ in alive]
            if tidy.compare(work, ends, news) is not None:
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
