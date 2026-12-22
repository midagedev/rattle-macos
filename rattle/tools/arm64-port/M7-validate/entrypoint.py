# SPDX-License-Identifier: Apache-2.0
"""Propose a single direct call from the verdict entry, then certify it in AnTT."""

from pathlib import Path

from boundary import item_id
from coverage_pages import numbers

HERE = Path(__file__).resolve().parent


def inspect_entry(main, items, offsets, symbols):
    kind, label, body = items[main]
    name = label.decode()
    if (kind != "function" or item_id(label) != main
            or sum(item[1] == label for item in items.values()) != 1):
        raise ValueError("expected an unambiguous, named entry")
    if len(body) != 58 or body[27] != 4:
        raise ValueError(f"unsupported entry {name}, expected a direct call with a u8 literal")
    target = body[30:38]
    if target not in items or items[target][0] != "function" or target == main:
        raise ValueError("missing or recursive entry target")
    if name + ".thunk" not in symbols:
        raise ValueError(f"missing unique code symbol for {name}")
    pc, row = symbols[name + ".thunk"]
    return dict(name=name, pos=offsets[main][2], payload=offsets[main][3], pc=pc, row=row,
                callee=items[target][1].decode(), argument=int.from_bytes(body[47:55], "little"))


def path_expr(name):
    return "[ " + ", ".join(numbers(n.encode()) for n in name.split("::")) + " ]"


def stage_call(src, lib, top, selected):
    i, child = next((i, s) for i, s in enumerate(selected) if s["name"] == top["callee"])
    if child["bits"] != 8 or child["literal"] is None:
        raise ValueError("expected an immediate u8 leaf as the entry target")
    (src / "Lookup.antt").write_bytes((HERE.parent / "M7-resolve/Lookup.antt").read_bytes())
    (src / "Program.antt").write_bytes((HERE / "Program.antt").read_bytes())
    slide = HERE.parent / "M7-validate-leaf/FetchSlide.antt"
    (src / "FetchSlide.antt").write_bytes(slide.read_bytes())
    packed = (HERE.parent / "M7-denotation/CallerPacked.antt").read_text()
    (src / "Call.antt").write_text((HERE / "Call.antt").read_text().replace("CALLER_PACKED", packed))
    lib = lib.replace("pub mod Bridge", """pub mod Bridge
pub mod FetchSlide
pub mod Call
pub mod Lookup
pub mod Program
from Validate.Program use Outcomes, execute
from Validate.Directory use body
from Validate.Call use identifier
from A64Dispatch.Call use caller
from A64Dispatch.Leaves use fn
from RattleLanguage.Syntax use Function
from std.List use List
from Prim.Native.Nat use ℕ
from Validate.Call use EntryEvidence, EntryAgreement, entry-sound""")
    paths = f'{path_expr(top["name"])} {path_expr(child["name"])}'
    args = (f'{top["pos"]} {child["pos"]} {top["pc"]} {child["pc"]} {child["trap"]} '
            f'{str(child["minus"]).lower()} {child["literal"]} {top["argument"]}')
    return lib + f"""
pub entry-evidence : EntryEvidence groups {paths} {args}
unfolding child_id
entry-evidence = (evidence-{i}, refl, refl, refl, refl, omega, refl,
    certify (thunkName {path_expr(top["name"])}) {top["pc"]} {top["row"]} refl,
    omega, omega, refl, refl, refl, refl, (refl, refl), (refl, refl, refl, refl), omega)

pub entry-agreement : (checksum-ok ≡ true) × EntryAgreement {args}
entry-agreement = (verified-sum, entry-sound groups {paths} {args} entry-evidence)

pub entry-outcomes : (decode : List ℕ → Function) →
    decode (body {top["pos"]}) ≡ caller (identifier {child["pos"]}) {top["argument"]} →
    decode (body {child["pos"]}) ≡ fn {str(child["minus"]).lower()} {child["literal"]} →
    Outcomes decode groups {top["pc"]} {child["pc"]}
entry-outcomes decode = execute decode groups {paths} {args} entry-evidence entry-agreement.1
"""
