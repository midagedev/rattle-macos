# SPDX-License-Identifier: Apache-2.0
"""Verify Rattle's internal register to stack transition."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

import fixture
import guards
import failure
import physical

here = Path(__file__).resolve().parent
base = here.parents[2]
project = json.loads((here/"antt-project.json").read_text())
project["mounts"] = {k: str((here/v).resolve()) for k, v in project["mounts"].items()}


def compile_sample(root, source):
    obj = root/"app.o"
    subprocess.run([os.environ["RATTLE_BIN"], "build", "--threads", "1", "--crate-name", "app",
                    "--output", obj, "--unproved", "--target", "aarch64-macos", "--baseline",
                    "--notes", "--library-crates", "core", f"core={base}/library/core/src/lib.rt",
                    f"app={here/source},core"], check=True, timeout=900)
    return obj


def run(obj, root):
    runtime = base/"compiler/backend/runtime/darwin"
    subprocess.run(["clang", "-arch", "arm64", obj, runtime/"shim.c", runtime/"threads.c",
                    "-o", root/"app"], check=True)
    status = subprocess.run([root/"app"], timeout=30).returncode
    if status != 42:
        raise ValueError(f"argument fixture returned {status}")


def check(root, model, mutations):
    (root/"antt-project.json").write_text(json.dumps(project))
    (root/"src").mkdir()
    path = root/"src/Lib.antt"
    path.write_text(model)
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", "src"]
    subprocess.run(cmd, cwd=root, check=True)
    for old, new, target in mutations:
        if model.count(old) != 1:
            raise ValueError(old)
        path.write_text(model.replace(old, new))
        p = subprocess.run(cmd, cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if p.returncode != 1 or f"in `{target}`" not in p.stdout:
            raise ValueError((target, p.stdout[:500]))
        print("Rejected", target, new)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    model = (here/"src/Lib.antt").read_text()
    model += "\n" + (here/"mixed.antt").read_text()
    model += "\n" + (here/"guards.antt").read_text()
    model += "\n" + (here/"failure.antt").read_text()
    model += "\n" + (here/"plan.antt").read_text()
    mutations = [
        ("cond (ltb f 8) (suc f) f", "cond (ltb f 9) (suc f) f", "counts"),
        ("edit (allocate kinds args bank n) (slot kinds n) (args n)",
         "edit (allocate kinds args bank n) (slot kinds n) (args (suc n))", "allocated"),
        ("cond (eqb i position) value (args i)", "cond (eqb i position) value (args position)", "changed-slot"),
        ("(load 8 out (parent - 24) ≡ code)", "(load 8 out (parent - 32) ≡ code + 1)", "error-exit"),
        ("cond (ge low limit) 0 3", "cond (ge low limit) 3 0", "classify"),
        ("store 8 prev (fp - 152)", "store 8 prev (fp - 144)", "result-word"),
        ("(load 8 done (fp + 8) ≡ link)\n    × ((p", "(load 8 done (fp + 8) ≡ link + 4)\n    × ((p", "mixed-return"),
        ("fp - (160 + 8 * i)", "fp - (152 + 8 * i)", "untouched"),
        ("(spill-test fp n) ≡ 0)", "(spill-test fp n) ≡ 1)", "checks"),
        ("cond unordered (2 ^ 64 - 1) 0", "cond unordered 0 0", "float-predicate"),
        ("(insert-bit y b) % 256 ≡ bit_or a b", "(insert-bit y b) % 256 ≡ bit_or a a", "low-or"),
        ("cond (ltb i 8) (floats i)", "cond (ltb i 9) (floats i)", "mixed-handoff"),
        ("vf gp current) (local (sp - 16) i)", "vf gp current) (local (sp - 16) 0)", "mixed-locals"),
        ("store 8 prev (fp - 96)", "store 8 prev (fp - 88)", "child-return"),
        ("store 8 saved (fp - 24)", "store 8 saved (fp - 16)", "caller-return"),
        ("cond (eqb x y) 0 1", "cond (eqb x y) 1 0", "matches"),
        ("104 + 8 * i", "96 + 8 * i", "protected"),
        ("(24 + 8 * i)", "(24 + 4 * i)", "spills"),
        ("load 8 result (sp - 8) ≡ lr", "load 8 result (sp - 16) ≡ lr", "nine"),
        ("(args (6 + k))\n\npub recover", "(args (5 + k))\n\npub recover", "recover"),
        ("fp + 16 + i * 8", "fp + 8 + i * 8", "addresses"),
        ("cond (ltb i 6) (regs i)", "cond (ltb i 7) (regs i)", "handoff"),
        ("(incoming fp (i - 6))", "(incoming fp (i - 5))", "handoff"),
    ]
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--address", action="store_true", help="check a 24-byte argument and a two-word result")
    mode.add_argument("--pair", action="store_true", help="check a two-word argument split across X5 and SP")
    mode.add_argument("--mixed", action="store_true", help="build the mixed f64 and integer fixture")
    parser.add_argument("object", nargs="?", type=Path, help="link and execute a trusted fixture object")
    args = parser.parse_args()
    if args.pair or args.address:
        import pair
        suite = pair
        name = "pair"
        projection = (here/"pair.antt").read_text()
        if args.pair:
            projection += "\n" + (here/"homes.antt").read_text()
        if args.address:
            import address
            suite = address
            name = "address"
            projection += "\n" + (here/"address.antt").read_text()
        if not args.object and not os.environ.get("RATTLE_BIN"):
            parser.error(f"provide RATTLE_BIN or the {name} fixture object")
        obj = args.object.resolve() if args.object else compile_sample(root, f"{name}.rt")
        run(obj, root)
        subprocess.run(["codesign", "--verify", root/"app"], check=True)
        extra, bad = suite.evidence(root, obj, base/"compiler/backend/runtime/darwin")
        check(root, model + "\n" + projection + extra, bad)
        raise SystemExit(0)
    if args.mixed and not args.object and not os.environ.get("RATTLE_BIN"):
        parser.error("provide RATTLE_BIN or the mixed fixture object")
    if args.object or os.environ.get("RATTLE_BIN"):
        source = "mixed.rt" if args.mixed else "app.rt"
        obj = args.object.resolve() if args.object else compile_sample(root, source)
        if args.mixed:
            import floating
            reader, proofs = floating.read, [floating.evidence, floating.comparisons, floating.returns]
        else:
            reader = fixture.read
            proofs = [fixture.evidence, fixture.combined, fixture.comparisons, fixture.epilogues]
        object_words = reader(obj)
        if args.mixed:
            floating.native_predicate(root, object_words[3])
        run(obj, root)
        subprocess.run(["codesign", "--verify", root/"app"], check=True)
        if reader(root/"app") != object_words:
            raise ValueError("object and executable disagree")
        guard_words = guards.read(obj, object_words)
        if guards.read(root/"app", object_words) != guard_words:
            raise ValueError("stack guard targets differ after linking")
        guards.native(root, guard_words)
        extra, bad = guards.evidence(object_words, guard_words)
        model += extra
        mutations += bad
        for proof in proofs:
            extra, bad = proof(*object_words)
            model += extra
            mutations += bad
        failure.exercise(root, obj, object_words, args.mixed, base/"compiler/backend/runtime/darwin")
        extra, bad = failure.evidence(object_words, args.mixed)
        replay, wrong = physical.evidence(object_words, args.mixed)
        extra += replay
        bad += wrong
        allocation, invalid = physical.plan(object_words, args.mixed)
        extra += allocation
        bad += invalid
        bridge, errors = failure.from_caller(object_words, args.mixed)
        extra += bridge
        bad += errors
        model += extra
        mutations += bad
        print("Checked", source, "baseline object, executable and exit status 42")
    check(root, model, mutations)
