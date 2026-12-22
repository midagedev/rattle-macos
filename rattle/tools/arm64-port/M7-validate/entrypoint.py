# SPDX-License-Identifier: Apache-2.0
"""Propose a single direct call from the verdict entry, then certify it in AnTT."""

from pathlib import Path
import runpy

from boundary import item_id
from coverage_pages import numbers
from symbols import symbols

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


def exit_proof(top, child):
    pair = "second" in top
    branch = "select" in child
    arg, rhs = top["argument"], top.get("second", child["literal"])
    if branch:
        answer = (max if child["select"] else min)(arg, rhs)
    elif "logical" in child:
        answer = (arg & rhs, arg ^ rhs, arg | rhs)[child["logical"]]
    else:
        answer = arg - rhs if child["minus"] else arg + rhs
    if not 0 <= answer < 256:
        raise ValueError("entry result out of range")
    top["result"] = answer
    mem_safety = "aligned fp lr frames.4"
    if pair:
        op = answer if "logical" in child else top["operation"]
        frame_args = f"{arg} {rhs} ({top['pc']} + z) {op}"
        if child["minus"] is not None:
            mem_safety = "entry-evidence.16 " + mem_safety
    else:
        frame_args = f"{arg} ({top['pc']} + z) {str(child['minus']).lower()} {rhs}"
        mem_safety += " entry-evidence.16"
    params = {
        "ENTRY_PC": top["pc"], "LEAF_PC": child["pc"],
        "ENTRY_WORDS": 16 if pair else 15,
        "LEAF_WORDS": top["leaf_words"],
        "INPUT_REGS": "(regs 0) (regs 1) (regs 6) (regs 17)" if pair else "(regs 0) (regs 6)",
        "TO_CPU": ".base" if pair else "",
        "STACK_BYTES": top["stack_bytes"],
        "STACK_ARGS": frame_args, "SNAPSHOT_BYTES": 160 if branch else 152 if pair else 144,
        "MEMORY_CALL": "" if pair else ".returning", "MEMORY_SAFE": mem_safety,
        "SNAPSHOT_FIELD": ".0" if pair else ".correspondence",
        "RETURN_BYTE": answer, "SAFE_INPUT": "entry-evidence.16" if child["minus"] is not None else "",
    }
    text = (HERE / "Exit.antt").read_text()
    for key, value in params.items():
        text = text.replace(key, str(value))
    return text


def paired(family):
    packed = (HERE.parent / "M7-denotation/CallPairPacked.antt").read_text()
    if family == "Binary":
        return (HERE / "CallPair.antt").read_text().replace("PAIR_CALL_TEMPLATE", packed)
    logical = family == "Logical"
    params = {
        "PAIR_CALL_TEMPLATE": packed, "FAMILY": family, "PACKED_LEAF": family.lower() + "-packed",
        "OP_TYPE": "ℕ" if logical else "Bool", "STACK_BYTES": "208" if logical else "224",
        "COUNT_DEFINITION": "count = size" if logical else "count _ = 33",
        "COUNT_IMPORT": "size," if logical else "", "VALID_OP": "child-ok.1" if logical else "",
    }
    text = (HERE / "CallValue.antt").read_text()
    for key, value in params.items():
        text = text.replace(key, value)
    return text


def stage_call(src, lib, top, selected, binary):
    i, child = next((i, s) for i, s in enumerate(selected) if s["name"] == top["callee"])
    pair = "second" in top
    branch = "select" in child
    logical = "logical" in child
    if child["bits"] != 8 or "compare" in child or pair != (child["literal"] is None):
        raise ValueError("expected matching u8 arithmetic, logical or min/max operands at the entry target")
    leaf = "Select" if branch else "Logical" if logical else "Binary" if pair else "Leaves"
    top["leaf_words"] = 33 if branch else 21 + int(bool(child.get("logical"))) if pair else 17
    top["stack_bytes"] = 224 if branch else 208
    op = str(child.get("select", child.get("logical", child["minus"]))).lower()
    safety = "" if branch or logical else ", omega"
    runner = "Caller" + (leaf if branch or logical else "Pair" if pair else "")
    top["runner"] = runner
    (src / "Lookup.antt").write_bytes((HERE.parent / "M7-resolve/Lookup.antt").read_bytes())
    startup = runpy.run_path(str(HERE.parent / "M7-startup/check.py"))
    (src / "Startup.antt").write_text(startup["render"](binary, top, symbols))
    (src / "Preserve.antt").write_text(startup["preserve"](top, child))
    (src / "StartupData.antt").write_bytes((HERE.parent / "M7-startup-data/StartupData.antt").read_bytes())
    fetches = ["FetchSlide"]
    if pair:
        fetches.append("FetchPair")
    if branch or logical:
        fetches.append("Fetch" + leaf)
    for name in fetches:
        (src / f"{name}.antt").write_bytes((HERE.parent / f"M7-validate-leaf/{name}.antt").read_bytes())
    packed = (HERE.parent / "M7-denotation/CallerPacked.antt").read_text()
    (src / "Call.antt").write_text((HERE / "Call.antt").read_text().replace("CALLER_PACKED", packed))
    modules = "".join(f"pub mod {name}\n" for name in [*fetches, "Startup", "StartupData", "Preserve", "Call", "Lookup"])
    if pair:
        (src / "Paired.antt").write_text(paired(leaf))
        modules += "pub mod Paired\n"
        call, caller, program = "Paired", "CallPair", "ProgramPair"
        leaf_args = f"u8 {op}"
        top["operation"] = op
        proof = "refl, refl, refl, refl, refl"
        main_args = args_end = f'{top["argument"]} {top["second"]}'
    else:
        call, caller, program = "Call", "Call", "Program"
        leaf_args = f'{op} {child["literal"]}'
        proof = "refl, refl, refl, refl"
        main_args = str(top["argument"])
        args_end = f'{child["literal"]} {main_args}'
    (src / f"{program}.antt").write_bytes((HERE / f"{program}.antt").read_bytes())
    memory = "CallerValue" if logical else runner if pair else "Bytes"
    lib = lib.replace("pub mod Bridge", f"""pub mod Bridge
{modules}pub mod {program}
from Validate.{program} use Outcomes, execute
from Validate.Directory use body
from Validate.Call use identifier
from A64Dispatch.{caller} use caller
from A64Dispatch.{leaf} use fn
from RattleLanguage.Syntax use Function, u8
from std.List use List
from Prim.Native.Nat use ℕ, ◌+◌, ◌-◌, ◌%◌, ◌^◌, ◌<◌, ◌≤◌
from native.Bool use eqb
from std.Path use ap, ◌∙◌
from std.Bool use Bool
from ValidateLeaf use Cpu, Store
from ValidateLeaf.Bytes use initial
from ValidateLeaf.{memory} use outer as frame-bytes
from DarwinMemory use Valid
from ValidateLeaf.{runner} use runCall
from Validate.FetchSlide use shiftedFetch
from Validate.Startup use Bank, State, Fits, Exited, startup, delivered, exit-state
from Validate.Preserve use live, trace, Saved, Separate, back, finish
from Validate.{call} use EntryEvidence, EntryAgreement, entry-sound""")
    paths = f'{path_expr(top["name"])} {path_expr(child["name"])}'
    args = (f'{top["pos"]} {child["pos"]} {top["pc"]} {child["pc"]} {child["trap"]} '
            f'{op} {args_end}')
    return lib + f"""
pub entry-evidence : EntryEvidence groups {paths} {args}
unfolding child_id
entry-evidence = (evidence-{i}, refl, refl, refl, refl, omega, refl,
    certify (thunkName {path_expr(top["name"])}) {top["pc"]} {top["row"]} refl,
    omega, omega, refl, refl, refl, refl, (refl, refl), ({proof}){safety})

pub entry-agreement : (checksum-ok ≡ true) × EntryAgreement {args}
entry-agreement = (verified-sum, entry-sound groups {paths} {args} entry-evidence)

pub entry-outcomes : (decode : List ℕ → Function) →
    decode (body {top["pos"]}) ≡ caller (identifier {child["pos"]}) {main_args} →
    decode (body {child["pos"]}) ≡ fn {leaf_args} →
    Outcomes decode groups {top["pc"]} {child["pc"]}{" " + op if pair else ""}
entry-outcomes decode = execute decode groups {paths} {args} entry-evidence entry-agreement.1
""" + exit_proof(top, child)
