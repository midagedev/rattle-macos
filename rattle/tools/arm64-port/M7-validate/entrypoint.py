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
    if len(body) not in (58, 69) or body[27] != 4:
        raise ValueError(f"unsupported entry {name}, expected a direct call with one or two u8 literals")
    target = body[30:38]
    if target not in items or items[target][0] != "function" or target == main:
        raise ValueError("missing or recursive entry target")
    if name + ".thunk" not in symbols:
        raise ValueError(f"missing unique code symbol for {name}")
    pc, row = symbols[name + ".thunk"]
    main_info = dict(name=name, pos=offsets[main][2], payload=offsets[main][3], pc=pc, row=row,
                callee=items[target][1].decode(), argument=int.from_bytes(body[47:55], "little"))
    if len(body) == 69:
        main_info["second"] = int.from_bytes(body[58:66], "little")
    return main_info


def path_expr(name):
    return "[ " + ", ".join(numbers(n.encode()) for n in name.split("::")) + " ]"


def stage_call(src, lib, top, selected):
    i, child = next((i, s) for i, s in enumerate(selected) if s["name"] == top["callee"])
    pair = "second" in top
    if (child["bits"] != 8 or child["minus"] is None or pair != (child["literal"] is None)):
        raise ValueError("expected matching u8 arithmetic operands at the entry target")
    (src / "Lookup.antt").write_bytes((HERE.parent / "M7-resolve/Lookup.antt").read_bytes())
    for name in (("FetchSlide", "FetchPair") if pair else ("FetchSlide",)):
        (src / f"{name}.antt").write_bytes((HERE.parent / f"M7-validate-leaf/{name}.antt").read_bytes())
    packed = (HERE.parent / "M7-denotation/CallerPacked.antt").read_text()
    (src / "Call.antt").write_text((HERE / "Call.antt").read_text().replace("CALLER_PACKED", packed))
    modules = "pub mod FetchSlide\npub mod Call\npub mod Lookup\n"
    minus = str(child["minus"]).lower()
    if pair:
        packed = (HERE.parent / "M7-denotation/CallPairPacked.antt").read_text()
        (src / "CallPair.antt").write_text((HERE / "CallPair.antt").read_text().replace("PAIR_CALL_TEMPLATE", packed))
        modules += "pub mod FetchPair\npub mod CallPair\n"
        call, program = "CallPair", "ProgramPair"
        leaf = "Binary"
        leaf_args = f"u8 {minus}"
        proof = "refl, refl, refl, refl, refl"
        main_args = args_end = f'{top["argument"]} {top["second"]}'
    else:
        call, program = "Call", "Program"
        leaf = "Leaves"
        leaf_args = f'{minus} {child["literal"]}'
        proof = "refl, refl, refl, refl"
        main_args = str(top["argument"])
        args_end = f'{child["literal"]} {main_args}'
    (src / f"{program}.antt").write_bytes((HERE / f"{program}.antt").read_bytes())
    lib = lib.replace("pub mod Bridge", f"""pub mod Bridge
{modules}pub mod {program}
from Validate.{program} use Outcomes, execute
from Validate.Directory use body
from Validate.Call use identifier
from A64Dispatch.{call} use caller
from A64Dispatch.{leaf} use fn
from RattleLanguage.Syntax use Function, u8
from std.List use List
from Prim.Native.Nat use ℕ
from Validate.{call} use EntryEvidence, EntryAgreement, entry-sound""")
    paths = f'{path_expr(top["name"])} {path_expr(child["name"])}'
    args = (f'{top["pos"]} {child["pos"]} {top["pc"]} {child["pc"]} {child["trap"]} '
            f'{minus} {args_end}')
    return lib + f"""
pub entry-evidence : EntryEvidence groups {paths} {args}
unfolding child_id
entry-evidence = (evidence-{i}, refl, refl, refl, refl, omega, refl,
    certify (thunkName {path_expr(top["name"])}) {top["pc"]} {top["row"]} refl,
    omega, omega, refl, refl, refl, refl, (refl, refl), ({proof}), omega)

pub entry-agreement : (checksum-ok ≡ true) × EntryAgreement {args}
entry-agreement = (verified-sum, entry-sound groups {paths} {args} entry-evidence)

pub entry-outcomes : (decode : List ℕ → Function) →
    decode (body {top["pos"]}) ≡ caller (identifier {child["pos"]}) {main_args} →
    decode (body {child["pos"]}) ≡ fn {leaf_args} →
    Outcomes decode groups {top["pc"]} {child["pc"]}
entry-outcomes decode = execute decode groups {paths} {args} entry-evidence entry-agreement.1
"""
