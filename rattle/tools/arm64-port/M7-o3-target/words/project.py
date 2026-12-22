# SPDX-License-Identifier: Apache-2.0
"""Puts the decoder of M7-follows, the original's O3 interface, Low and the ARM64 target in one AnTT project.

    make(WORK) -> the project's folder

The decoder is not copied by hand: M7-follows/check.py makes its assembler, and this takes the folder that it
would check. The other crates' specs are linked, and their types come from the .rt files.
"""
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys

HERE = Path(__file__).resolve().parent
TREE = HERE.parents[3]
O3 = TREE / "compiler/backend/codegen/optimizing"
BASELINE = TREE / "compiler/backend/codegen/baseline/refinement"
MOUNTS = TREE / "build/mounts"
STUB = '#!/bin/sh\ncp -R "$PWD" "$DECODER_OUT"\nexit 1\n'

LOGIC = {
    "RattleDenotation": "logic/semantics/denotation", "RattleFloats": "logic/floats",
    "RattleFunction": "compiler/backend/refinement/function", "RattleIeee": "logic/semantics/ieee",
    "RattleInstances": "compiler/backend/refinement/instances", "RattleIntegers": "logic/semantics/integers",
    "RattleLanguage": "logic/semantics/language", "RattleLemmas": "compiler/lemmas",
    "RattleLists": "compiler/base/lists", "RattleMachine": "logic/semantics/machine",
    "RattleMemory": "logic/semantics/memory", "RattleSep": "logic/sep",
    "RattleTables": "compiler/backend/abi/tables/model", "RattleTrees": "logic/semantics/trees",
    "RattleUsable": "compiler/backend/abi/layout/usable", "native": "antt/lib/native", "std": "antt/lib",
}
OPEN = "from Prim.Native.Nat use ℕ\nfrom std.Bool use Bool\nfrom std.List use List\n"
# (crate, its folder, the modules of its specs, its .rt file, the types wanted, the types that they use)
CRATES = [
    ("ids", O3 / "ir/ids", ["Rows"], "src/lib.rt", "FnId|Label|Run|Case", ""),
    ("wide_run", O3 / "run", ["Run", "Places", "Processor", "Steps"], None, None, None),
    ("wide_low", O3 / "ir/low", ["Func", "Graph", "Target", "Meaning"], "src/lib.rt", "Loc|Inst|Term|Block",
     "from Rattle.ids.types use Case, FnId, Label, Run\nfrom Rattle.machine.types use Reg, Vreg\n"),
    ("a64_target", HERE.parent / "target", ["Meaning"], "src/lib.rt", "SumOp|Cond|Op",
     "from Rattle.machine.types use Reg, Size\n"),
    ("o3_interface", TREE / "compiler/backend/codegen/common/interface",
     ["Names", "Held", "Return", "Scene", "At", "At/Frame", "At/Boundary", "At/Emitted", "Frame", "Boundary", "Emitted"], None, None, None),
]
# types.awk writes no type with two parameters, so this one is by hand.
ROUTINES = "".join(f"""
{name}_encodes : passes {name}_lines ≡ true
unfolding assembled passes encode {name}_lines little_endian
{name}_encodes = refl

pub {name}_is_tidy : are_tidy (assembled {name}_lines) ≡ true
unfolding assembled encode {name}_lines little_endian
{name}_is_tidy = refl

pub has_{name} : (image : Linked) (base : ℕ) → base + 2 ^ 30 < 2 ^ 47 → base + length (assembled {name}_lines) ≤ image.end
    → HasText image.text base (assembled {name}_lines) → HasFragment image base {fragment}
unfolding {name}_lines
has_{name} image base low ends text = has_fragment {name}_routine (has_listing image {name}_lines base {name}_encodes low ends text)
""" for name, fragment in [("copy", "CopyRoutine"), ("fill", "FillRoutine"), ("compare", "CompareRoutine"),
                           ("remainder", "RemainderRoutine")])
ROWS = """
pub record Rows (I K : Type 0) : Type 0 where
""" + "".join(f"  pub {name} : {kind}\n" for name, kind in [
    ("id", "FnId"), ("blocks", "List K"), ("nblocks", "ℕ"), ("insts", "List I"), ("ninsts", "ℕ"),
    ("cases", "List Case"), ("ncases", "ℕ"), ("nregs", "ℕ"), ("nxmms", "ℕ"), ("outgoing", "ℕ"),
    ("area", "ℕ"), ("full", "Bool")])


def types(path, wanted, uses):
    text = "#file . \n" + re.sub(r"^pub struct A64;.*", "", path.read_text(), flags=re.M | re.S)
    text = text.replace("#file . ", f"#file . ({wanted})")
    out = subprocess.run(["gawk", "-f", TREE / "bootstrap/mounts/types.awk"], input=text, text=True, check=True,
                         capture_output=True).stdout
    # A constructor of a type with a parameter gives that type at the parameter.
    for name, parameter in re.findall(r"pub data (\w+) \((\w+) : Type 0\)", out):
        head, _, rest = out.partition(f"pub data {name} ({parameter} : Type 0)")
        body, gap, tail = rest.partition("\n\n")
        out = head + f"pub data {name} ({parameter} : Type 0)" + re.sub(rf"(→|:) {name}$", rf"\1 {name} {parameter}", body, flags=re.M) + gap + tail
    return OPEN + uses + re.sub(r"(\w+)<(\w+)>", r"\1 \2", out)


def routines():
    """The original's lines of the four routines, over `Listing.antt` in place of its own."""
    text = (TREE / "compiler/backend/codegen/common/witness/lemmas/Linking/Routines.antt").read_text()
    head, _, rest = text.partition("-- ## Lines that are a fragment\n")
    body = rest.partition("-- ## The slots\n")[0].replace(" sample_limits (λ name. name)", "")
    body = body.replace("AreListed sample_limits λ name. name", "AreListed")
    imports = "".join(re.findall(r"^from [^\n]*(?:\n    [^\n]*)*\n", head, re.M))
    imports = re.sub(r"^from (Rattle\.(o3_witness|table\w*|assembler\.specs\.Encoding|object)|RattleTable)[^\n]*(\n    [^\n]*)*\n",
                     "", imports, flags=re.M)
    imports = imports.replace("Loaded use Linked", "Loaded use HasText, Linked").replace("◌<◌, ◌^◌", "◌<◌, ◌^◌, ◌≤◌", 1)
    body = re.sub(r"^pub (\w+_lines : List Line)", r"unfoldable pub \1", body, flags=re.M)
    return imports + ("from A64Words.Listing use AreListed, Bind, Emit, Goto, IsListed, Line, are_tidy, assembled, has_listing, passes\n"
                      "from Rattle.assembler.specs.Encoding use encode\n"
                      "from Rattle.object.specs.Code use little_endian\n") + body + ROUTINES


def make(work):
    root = Path(work).resolve() / "project"
    shutil.rmtree(root, ignore_errors=True)
    (root / "src").mkdir(parents=True)
    stub = root / "stub.sh"
    stub.write_text(STUB)
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    decoder = root / "assembler"
    subprocess.run([sys.executable, HERE.parents[1] / "M7-follows/check.py"], capture_output=True,
                   env={**os.environ, "ANTT": str(stub), "DECODER_OUT": str(decoder)})
    if not (decoder / "src/specs/Arm64.antt").exists():
        raise SystemExit("M7-follows/check.py made no decoder. bootstrap/mounts/generate.sh has to run first.")
    # The original's proof of the baseline compiler, over this assembler.
    refinement = root / "x64_refinement/src"
    shutil.copytree(BASELINE / "specs", refinement / "specs")
    shutil.copytree(BASELINE / "lemmas", refinement / "specs/Lemmas")
    (refinement / "Lib.antt").write_text("pub mod specs\n")
    (refinement / "specs/Lib.antt").rename(refinement / "specs.antt")
    for crate, folder, specs, source, wanted, uses in CRATES:
        src = root / crate / "src"
        (src / "specs").mkdir(parents=True)
        for name in specs:
            (src / f"specs/{name}.antt").parent.mkdir(exist_ok=True)
            (src / f"specs/{name}.antt").symlink_to(folder / f"specs/{name}.antt")
        (src / "specs.antt").write_text("".join(f"pub mod {name}\n" for name in specs if "/" not in name))
        if source:
            text = types(folder / source, wanted, uses)
            (src / "types.antt").write_text(text + (ROWS if crate == "wide_low" else ""))
        (src / "Lib.antt").write_text("pub mod specs\n" + ("pub mod types\n" if source else ""))
    for path in sorted((HERE / "src").glob("*.antt")):
        (root / "src" / path.name).symlink_to(path)
    (root / "src/Routines.antt").write_text(routines())
    own = ["assembler", "x64_refinement", *(crate[0] for crate in CRATES)]
    places = {name: TREE / path for name, path in LOGIC.items()}
    places |= {f"Rattle.{c}": MOUNTS / c for c in ("base", "layout", "machine", "object")}
    places |= {f"Rattle.{c}": root / c for c in own}
    for name, folder in [("A64Words", root), *((f"Rattle.{c}", root / c) for c in own)]:
        # AnTT wants each library to name the libraries that it uses, and no others.
        text = "".join(p.read_text() for p in (folder / "src").rglob("*.antt"))
        used = set(re.findall(r"\b(Rattle\.[a-z0-9_]+|Rattle[A-Za-z0-9]+|std|native)\.", text)) - {name}
        mounts = {name: "."} | {u: str(places[u]) for u in sorted(used) if u in places}
        (folder / "antt-project.json").write_text(json.dumps(
            {"name": "Words_" + folder.name, "mounts": mounts, "native-extensions": ["nat", "char", "string"]}, indent=1))
    return root


if __name__ == "__main__":
    print(make(sys.argv[1]))
