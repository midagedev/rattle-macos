# SPDX-License-Identifier: Apache-2.0
"""Checks the proofs of `a64_target` and `a64_select` natively, and refuses changed copies.

    check.py [--upstream] [--mutations] [WORK]

RATTLE_BIN names the compiler. RATTLE_PROVE_CACHE names a cache of tools/prove/rattle-prove that
holds the proved standard library. WORK keeps the contracts of the crates below for the next run.
--upstream also checks the theorems of the original's passes that the demo runs.
"""
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
TREE = HERE.parents[2]
OWN = "//tools/arm64-port/M7-o3-target"
PASSES = "//compiler/backend/codegen/optimizing/passes"
LIBRARY = ["core", "os", "access", "global", "alloc", "heap", "std"]
RATTLE = os.environ.get("RATTLE_BIN", "rattle")

# (crate, file, text, its replacement, what the refusal says)
MUTATIONS = [
    ("target", "src/pairs.rt", "p.read(b, b2);\n            p.write", "p.read(a, a2);\n            p.write",
     "Answers/Pairs.antt"),
    ("target", "src/regs.rt", "| Op::Mov { dst, .. }\n", "| Op::Mov { src: dst, .. }\n",
     "Answers/Regs.antt"),
    ("target", "src/lib.rt", "Op::Set { dst, .. } => Some(dst)", "Op::Set { .. } => Some(SP)",
     "Answers/Root.antt"),
    ("select", "src/lines.rt", "let op = SumOp::Sub;", "let op = SumOp::Add;", "one has `Sub`"),
    ("select", "src/lines.rt", "Op::Cmp { s, a, b }", "Op::Cmp { s, a: b, b: a }",
     "in_gpr-b.result"),
    ("select", "src/lines.rt", "bits < 4096", "bits < 8192", "lines-small"),
    ("select", "src/lines.rt", "mid::Cond::Ult => Cond::Lo", "mid::Cond::Ult => Cond::Lt",
     "lines-cond_for"),
    ("select", "src/lines.rt", "Term::Jcc { cond, yes, no }", "Term::Jcc { cond, yes: no, no: yes }",
     "lines-branch"),
    ("select", "src/places.rt", "n <= 28", "n <= 27", "Answers/Places.antt"),
    ("select", "specs/Conds.antt", "MidCond.Ugt = Cond.Hi", "MidCond.Ugt = Cond.Hs",
     "Compared.antt"),
]


class Checker:
    def __init__(self, work, own=HERE, below=None):
        self.work, self.own, self.below = work, own, below
        self.crates, self.order = {}, []
        cache = os.environ.get("RATTLE_PROVE_CACHE")
        if not cache:
            raise SystemExit("set RATTLE_PROVE_CACHE to a cache of rattle-prove")
        self.proved = Path(cache)
        self.library = {n: next(self.proved.glob(f"crates/{n}-*")) for n in LIBRARY}

    def folder(self, path):
        own = OWN.lstrip("/")
        return self.own / path[len(own) + 1:] if path.startswith(own) else TREE / path

    def add(self, label):
        path, _, name = label.lstrip("/").partition(":")
        name = name or path.rsplit("/", 1)[-1]
        if name in self.crates or name in LIBRARY:
            return name
        folder = self.folder(path)
        rules = re.finditer(r"^rattle_library\((.*?)^\)", (folder / "BUILD.bazel").read_text(), re.M | re.S)
        rule = next(m[1] for m in rules if f'name = "{name}"' in m[1])
        listed = re.search(r"deps = \[(.*?)\]", rule, re.S)
        depth = re.search(r"needs_type_depth = (\d+)", rule)
        self.crates[name] = crate = {
            "folder": folder, "depth": ["--max-type-depth", depth[1]] if depth else [],
            "const": "const_eval = True" in rule}
        labels = re.findall(r'"([^"]+)"', listed[1]) if listed else []
        crate["deps"] = [self.add(f"//{path}{d}" if d.startswith(":") else d) for d in labels]
        self.order.append(name)
        return name

    def run(self, name, step, words):
        result = subprocess.run([RATTLE, step, *map(str, words)], stdin=subprocess.DEVNULL,
                                capture_output=True, text=True)
        return result.returncode, result.stdout + result.stderr

    def must(self, name, step, words):
        code, text = self.run(name, step, words)
        if code:
            raise SystemExit(f"{name} {step} ended with {code}:\n{text[:4000]}")

    def logic(self):
        """The logic of the compiler's front end, over the standard library's that is checked."""
        proved = next(self.proved.glob("logic-*"))
        lines, words = (proved / "logic.hashes").read_text(), []
        for name, path in (row.split() for row in (proved / "sets").read_text().splitlines()):
            words += ["--logic", f"{name}={proved}/call-table/src" if path == "@table"
                      else f"{name}={TREE}/{path}/src"]
        build = (TREE / "compiler/BUILD.bazel").read_text()
        front = re.search(r'name = "front_logic".*?libraries = \{(.*?)\}', build, re.S)[1]
        for label, name in re.findall(r'"([^"]+)": "([^"]+)"', front):
            source = TREE / label.lstrip("/").partition(":")[0] / "src"
            files = sorted(str(p.relative_to(source)) for p in source.rglob("*.antt"))
            data = b"".join((source / f).read_bytes() + b"\0" for f in files)
            lines += f"{name} {hashlib.sha256(len(data).to_bytes(8, 'little') + data).hexdigest()} {' '.join(files)}\n"
            words += ["--logic", f"{name}={source}"]
        folder = (self.below or self.work) / "logic"
        hashes, checked = folder / "logic.hashes", folder / "checked"
        if not (folder / "done").exists() or hashes.read_text() != lines:
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir(parents=True)
            hashes.write_text(lines)
            subprocess.run(["cp", "-R", proved / "checked", checked], check=True)
            self.must("logic", "logic", ["--crate-name", "core", "--library-crates", "core", "--threads", "1",
                                         "--output", checked, "--logic-hashes", hashes, *words])
            (folder / "done").touch()
        return ["--logic-hashes", hashes, *words, "--checked-logic", checked]

    def output(self, name):
        if name in self.library:
            return self.library[name]
        shared = self.below and not self.crates[name]["folder"].is_relative_to(self.own)
        return (self.below if shared else self.work) / "crates" / name

    def check(self, labels):
        """The first refusal, as (crate, step, text), or None."""
        named = [self.add(label) for label in labels]
        logic = self.logic()
        for name in self.order:
            crate, out = self.crates[name], self.output(name)
            folder, root = crate["folder"], crate["folder"] / "src/lib.rt"
            deps = ["core", *(d for d in crate["deps"] if d != "core")]

            def files(kind, flag):
                return [w for d in deps for w in (flag, self.output(d) / f"{d}.{kind}")]

            def antt(sub, mount):
                found = sorted((folder / sub).rglob("*.antt")) if (folder / sub).is_dir() else []
                return [w for p in found for w in ("--antt", f"{mount}{p.relative_to(folder / sub)}={p}")]

            digest = hashlib.sha256(Path(shutil.which(RATTLE)).read_bytes())
            for p in sorted(folder.rglob("*")):
                part = p.relative_to(folder).parts[0]
                if p.suffix in (".rt", ".antt") and part not in ("proofs", "tests"):
                    digest.update(str(p.relative_to(folder)).encode() + p.read_bytes())
            for d in crate["deps"]:
                if d in self.crates:
                    digest.update((self.output(d) / "key").read_bytes())
            interfaces, layouts = files("interface", "--interface"), files("rtc", "--codegen-interface")
            begin = ["--crate-name", name, "--threads", "1", "--target", "aarch64-macos"]
            contracts = [w for d in [*LIBRARY, *(d for d in deps if d not in LIBRARY)]
                         for w in ("--contracts", self.output(d) / f"{d}.contracts")]
            shared = [*logic, *crate["depth"], *interfaces, *(layouts if crate["const"] else []), *contracts]
            if not (out / "key").exists() or (out / "key").read_text() != digest.hexdigest():
                shutil.rmtree(out, ignore_errors=True)
                out.mkdir(parents=True)
                self.must(name, "interface", [*begin, "--output", out / f"{name}.interface", *interfaces,
                                              *layouts, "--codegen-output", out / f"{name}.rtc", root])
                code, text = self.run(name, "contracts", [
                    *begin, "--library-crates", ",".join(LIBRARY), "--output", out / f"{name}.contracts",
                    *shared, *antt("specs", ""), *antt("lemmas", "Lemmas/"),
                    *self.impls(folder), "--untracked", root])
                if code:
                    return name, "contracts", text
                (out / "key").write_text(digest.hexdigest())
            if name in named:
                code, text = self.run(name, "theorem", [
                    *begin, "--output", out / f"{name}.theorem", *shared, "--contracts",
                    out / f"{name}.contracts", *antt("proofs", ""), "--untracked", root])
                if code:
                    return name, "theorem", text
                print(f"{name}: theorem accepted", flush=True)
        return None

    def impls(self, folder):
        proofs = folder / "proofs"
        for p in [proofs / "Impls.antt", *sorted((proofs / "Impls").rglob("*.antt"))]:
            if p.exists():
                yield from ("--antt", f"../proofs/{p.relative_to(proofs)}={p}")


def accept(work, labels):
    refusal = Checker(work).check(labels)
    if refusal:
        raise SystemExit("{} {}:\n{}".format(*refusal)[:6000])


def mutate(work):
    changed = work / "changed"
    for number, (crate, file, old, new, says) in enumerate(MUTATIONS):
        shutil.rmtree(changed, ignore_errors=True)
        shutil.copytree(HERE, changed / "source")
        path = changed / "source" / crate / file
        text = path.read_text()
        if old not in text:
            raise SystemExit(f"change {number}: {file} has no {old!r}")
        path.write_text(text.replace(old, new, 1))
        refusal = Checker(changed / "work", changed / "source", work).check([f"{OWN}/{crate}:a64_{crate}"])
        if refusal is None or says not in refusal[2]:
            raise SystemExit(f"change {number} to {file} was not refused as `{says}`: {str(refusal)[:3000]}")
        print(f"changed {crate}/{file} refused at {refusal[1]}: {says}", flush=True)
    shutil.rmtree(changed)


def main(work, options):
    accept(work, [f"{OWN}/target:a64_target", f"{OWN}/select:a64_select"])
    if "--mutations" in options:
        mutate(work)
    if "--upstream" in options:
        for label in ("tails", "check_alloc", "share", "select_base", "order:block_order", "alloc:register_alloc"):
            accept(work, [f"{PASSES}/{label}"])


if __name__ == "__main__":
    options = {a for a in sys.argv[1:] if a.startswith("--")}
    if options - {"--upstream", "--mutations"}:
        raise SystemExit(__doc__)
    paths = [a for a in sys.argv[1:] if a not in options]
    if paths:
        folder = Path(paths[0]).resolve()
        folder.mkdir(parents=True, exist_ok=True)
        main(folder, options)
    else:
        with tempfile.TemporaryDirectory() as folder:
            main(Path(folder), options)
