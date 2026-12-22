#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Recheck a translation certificate with the compiler's generated MIR grammar."""
import argparse
from importlib.util import module_from_spec, spec_from_file_location
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys

from check import check, directory
import crates
import artifacts
from prelude import Cache

HERE = Path(__file__).resolve().parent
PORT = HERE.parent
sys.path.insert(0, str(PORT / "M7-replay"))
import replay
import relink
sys.path.insert(0, str(PORT / "M7-parse-all"))
import parse_all
import canonical
spec = spec_from_file_location("m7_denotation", PORT/"M7-denotation/check.py")
denotation = module_from_spec(spec)
spec.loader.exec_module(denotation)


def imports(text):
    """Place the portable AnTT modules in a fresh namespace in mir.specs."""
    def rename(match):
        name = match[1]
        if name.startswith("A64Dispatch."):
            return "from Rattle.mir.specs." + name.split(".", 1)[1]
        if name == "A64Resolve":
            name = "Resolve"
        elif name == "A64TwoCalls":
            name = "TwoCalls"
        elif name == "ValidateTwo":
            name = "Two"
        elif name.startswith("ValidateLeaf"):
            name = "Leaf" + name[len("ValidateLeaf"):].replace(".", "")
        elif name.startswith("Validate."):
            name = name.split(".", 1)[1]
        return "from Rattle.mir.specs.V" + name

    text = re.sub(r"^pub mod \w+\n", "", text, flags=re.M)
    return re.sub(r"^from ((?:ValidateLeaf|ValidateTwo|Validate|A64Dispatch|A64Resolve|A64TwoCalls|DarwinMemory|DarwinFrame)[.\w]*) use",
                  lambda m: rename(m) + " use", text, flags=re.M)


def sources(directory, families):
    if (directory / "Preserve.antt").exists() and "Compare" not in families:
        families = ("Compare", *families)
    for project, name in (("M7-memory", "DarwinMemory"), ("M7-frame-preservation", "DarwinFrame")):
        yield name, PORT / project / "src/Lib.antt"
    for name in ("Lib", "Wide", "Pair", "Caller", "Bytes", "Slide", *families):
        if name == "Slide" and not (directory / "FetchSlide.antt").exists():
            continue
        if name == "CallLogical":
            yield "LeafCallerValue", PORT / "M7-validate-leaf/src/CallerValue.antt"
        if name in ("CallPair", "CallSelect", "CallLogical"):
            name = "Caller" + name[4:]
        yield "Leaf" + ("" if name == "Lib" else name), PORT / f"M7-validate-leaf/src/{name}.antt"
    if (directory / "Lookup.antt").exists():
        yield "Resolve", PORT/"M7-resolve/src/Lib.antt"
    if (directory / "Twice.antt").exists():
        yield "Two", PORT/"M7-validate-two/src/Lib.antt"
        yield "TwoCalls", PORT/"M7-two-calls/src/Lib.antt"
    for path in sorted(directory.glob("*.antt")):
        yield path.stem, path


def families(report):
    if "sequence" in report:
        return ("Logical", "Compare", "Select")
    selected = {key for item in report["functions"] for key in item}
    if "select" in selected:
        selected.add("compare")  # the branch proof imports the comparison model
    if "second" in report.get("entry", {}):
        selected.add("callpair")
    return tuple(name for name in ("Logical", "Compare", "Select", "CallPair") if name.lower() in selected)


def certificate(work, report, root, args, data, proof, units, exe, checker):
    extra = families(report)
    runner = report.get("entry", {}).get("runner")
    if runner in ("CallerSelect", "CallerLogical"):
        extra += (runner.replace("Caller", "Call"),)
    denotation.stage_modules(None, work, root, args, extra)
    modules = {}
    for key, path in sources(work/"portable/src", extra):
        modules["V" + key] = imports(path.read_text())
    replay_dir = work / "retained"
    replay_dir.mkdir()
    groups, _ = directory(data)
    for name in replay.stage(replay_dir, proof, data, groups, units=units):
        modules["V" + name] = imports((replay_dir / f"{name}.antt").read_text())
    if "entry" in report or "sequence" in report:
        resolve = PORT / "M7-resolve"
        if "sequence" in report:
            modules["VResolve"] = imports((resolve / "src/Lib.antt").read_text())
            modules["VLookup"] = imports((resolve / "Lookup.antt").read_text())
        render = runpy.run_path(str(resolve / "native_statics.py"))["render"]
        modules["VStatics"] = render(data, directory)
        modules["VLoad"] = (resolve / "NativeLoad.antt").read_text()
        modules["VLinkOrder"] = (resolve / "LinkOrder.antt").read_text()
        modules["VPlatform"] = (resolve / "NativePlatform.antt").read_text()
        modules["VBundle"] = (resolve / "NativeBundle.antt").read_text()
        top = report.get("entry", {})
        unique = runpy.run_path(str(PORT / "M7-unique-return/unique.py"))["modules"]
        modules.update(unique(imports, twice=top.get("twice", False), pair="second" in top))
        modules["VExitClaim"] = imports((PORT / "M7-exit-claim/src/Lib.antt").read_text().replace(
            "from A64UniqueReturn.", "from Rattle.mir.specs.VUnique"))
    if "entry" in report:
        child = next(s for s in report["functions"] if s["name"] == top["callee"])
        render = runpy.run_path(str(PORT / "M7-rto-call/check.py"))["render_checked"]
        objects = render(proof, top, child)
        layout = runpy.run_path(str(PORT / "M7-rto-layout/check.py"))
        image = exe.read_bytes()
        top["object_layout"] = layout["supports"](image, proof, top, child)
        top["object_recipes"] = top["object_layout"] and layout["supports_recipes"](image)
        top["startup_stubs"] = False
        if top["object_layout"]:
            objects.update(layout["render"](proof, top, child))
            if top["object_recipes"]:
                objects.update(layout["render_recipes"]())
                stubs = runpy.run_path(str(PORT / "M7-startup-stubs/check.py"))
                if top["darwin_stack_policy"] and stubs["supports"](image):
                    objects.update(stubs["render"](image))
                    objects.update(stubs["render_registers"]())
                    bound = runpy.run_path(str(PORT / "M7-bound-world/check.py"))
                    objects.update(bound["render"]())
                    top["startup_stubs"] = True
        for name, text in objects.items():
            modules["V" + name] = imports(text)
    else:
        # The application can call many library functions even when its
        # own MIR is outside the direct-entry execution proof.
        layout = runpy.run_path(str(PORT / "M7-rto-many/check.py"))
        image = exe.read_bytes()
        reason, names, count = layout["inspect_profile"](proof, data, image, groups)
        report["object_prefix"] = {"functions": names, "files": count, "limitation": reason}
        if reason is None:
            if not names or not {s["name"] for s in report["functions"]}.issubset(names):
                raise ValueError("loaded text prefix omits a selected function")
            modules["VLeafSlide"] = imports((PORT / "M7-validate-leaf/src/Slide.antt").read_text())
            modules["VFetchSlide"] = imports((PORT / "M7-validate-leaf/FetchSlide.antt").read_text())
            for name, text in layout["render"](proof, data, image, groups).items():
                modules["V" + name] = imports(text)
            modules["VManySelected"] = imports(layout["render_selected"](names, report["functions"]))
    modules["VParsed"] = parse_all.render(data)
    report["framed_functions"] = sum(1 for _ in parse_all.positions(data))
    report["framed_declarations"] = sum(1 for _ in parse_all.declarations(data))
    modules["VTyped"] = typed(report)
    if "sequence" in report:
        seq = runpy.run_path(str(PORT / "M7-sequence/sequence.py"))
        modules.update(seq["stage"](data, report, imports))
    verdict = proof / (exe.name + ".mir")
    report["verdict_modules"] = artifacts.verdict_modules(verdict, report.get("entry"), units)
    if "entry" in report:
        link = runpy.run_path(str(PORT / "M7-verdict-link/verdict_link.py"))
        if not link["supports"](report):
            raise ValueError("entry has no retained quotation proof")
        modules["VVerdictLink"] = link["render"](verdict, report, checker, units=units)
        top["quoted_verdict"] = True
        if top["startup_stubs"]:
            modules["VFinal"] = (HERE / "Final.antt").read_text().replace("RETURN_BYTE", str(top["result"]))
    if report.get("crates"):
        modules["VCrates"] = crates.render(report)
    lib = work/"Lib.antt"
    lib.write_text(lib.read_text() + "".join(f"pub mod {name}\n" for name in modules))
    for name, text in modules.items():
        path = work / f"{name}.antt"
        path.write_text(text)
        args.extend(["--antt", f"{name}.antt={path}"])
    return list(modules)


def checked_body(label, pos, fn, template, parser):
    return f"""
pub parsed-{label} : Parsed {pos} ({fn})
parsed-{label} =
    (ap remainder ({template}) ∙ ({parser}).1,
     ap decoded ({template}) ∙ ({parser}).2)
"""


def function(i, s):
    minus = str(s["minus"]).lower()
    c = s["literal"]
    pc, pos, bits = s["pc"], s["pos"], s["bits"]
    if c is None:
        index = {8: 0, 16: 1, 32: 2, 64: 3}[bits]
        args = "s k f l x y b t"
        safe = "x < 2 ^ 64 → y < 2 ^ 64"
        proofs = "xf yf"
        state_args = "k (pair (cpu 0 s f l x b g m) y t)"
        count = 19 if bits == 64 else 21
        if "select" in s:
            op = str(s["select"]).lower()
            fn = f"select-fn u{bits} {op}"
            parser = f"(select-ops {op}).{index}"
            count += 12
            runner = f"runSelect (select-fuel {bits})"
        elif "compare" in s:
            op = s["compare"]
            fn = f"compare-fn u{bits} {op}"
            parser = f"(compare-ops {op}).{index}"
            count += 3
            runner = f"runCompare (compare-fuel {bits})"
        elif "logical" in s:
            op = s["logical"]
            fn = f"logical-fn u{bits} {op}"
            parser = f"(logical-ops {op}).{index}"
            count += int(op != 0)
            runner = f"runLogical (logical-fuel {bits} {op})"
        else:
            fn = f"pair-fn u{bits} {minus}"
            parser = f"(pairs {minus}).{index}"
            safe += f" → SafePair {bits} {minus} x y"
            proofs += " safe"
            runner = f"runPair (fuelPair {bits})"
        state = f"{runner} (fetch {pc} {count}) {state_args}"
        value = "out.base.acc"
        inputs = f"int u{bits} (pos (x % (2 ^ {bits}))), int u{bits} (pos (y % (2 ^ {bits})))"
    elif bits == 8:
        fn = f"fn {minus} {c}"
        parser = f"decodes {minus} {c}"
        args = "s k f l x b"
        safe = f"Safe {minus} x {c}"
        proofs = "safe"
        state = f"run 16 (fetch {pc} 17) k (cpu 0 s f l x b g m)"
        value = "out.acc"
        inputs = "int u8 (pos (x % 256))"
    else:
        fn = f"wide-fn u{bits} {minus} {c}"
        parser = f"parse{bits} {minus} {c} omega"
        args = "s k f l x b"
        safe = f"x < 2 ^ 64 → SafeWide {bits} {minus} x {c}"
        proofs = "xf safe"
        state = f"runWide (fuelWide {bits}) (fetch {pc} {16 if bits == 64 else 17}) k (cpu 0 s f l x b g m)"
        value = "out.acc"
        inputs = f"int u{bits} (pos (x % (2 ^ {bits})))"
    observed = "bool (eqb out.base.acc 1)" if "compare" in s else f"int u{bits} (pos {value})"
    result = f"(agreement-{i}.1.3 {args} g m low room {proofs})"
    if c is not None and bits == 8:
        result += ".1"
    return checked_body(i, pos, fn, f"agreement-{i}.1.0", parser) + f"""
pub typed-{i} : ({args} : ℕ) → (g : Bool) → (m : Store) →
    s < 2 ^ 63 → k + {128 if "select" in s else 112} ≤ s → {safe} →
    let out = {state} in
    (ctx : Context) → run_function ctx (decoded (body {pos})) [ {inputs} ] ≡
        pure ({observed})
typed-{i} {args} g m low room {proofs} ctx = rw (parsed-{i}.1) ({result} ctx)
"""


def entry(top, items):
    i, child = next((i, item) for i, item in enumerate(items) if item["name"] == top["callee"])
    pos, dest, pc, dst = top["pos"], child["pos"], top["pc"], child["pc"]
    arg = top["argument"]
    ident = f"(identifier {dest})"
    answer = top["result"]
    safety = " entry-evidence.16" if child["minus"] is not None else ""
    op = " " + top["operation"] if "second" in top else ""
    if top.get("twice"):
        parse = f"parse-main-twice {ident} {arg} omega omega"
        fn = f"main-twice {ident} {arg}"
        state_args = "s k f l x b"
        machine = f"runTwice {pc} {dst} (fetch {pc} 19) (fetch {dst} 17) k s f l x b g m"
        acc = "out.acc"
        params = f'{arg} {str(child["minus"]).lower()} {child["literal"]}'
        leaf = f'fn {str(child["minus"]).lower()} {child["literal"]}'
        path = f"""twice-path p a id {params} {top["intermediate"]} out.acc main-at leaf-at
            calls.2 calls.3 calls.4 calls.5 calls.6"""
    elif "second" in top:
        values = f"{arg} {top['second']}"
        parse = f"parse-main-pair {ident} {values} omega omega omega"
        fn = f"main-pair {ident} {values}"
        state_args = "s k f l x y r t"
        words = top["leaf_words"]
        machine = f"runCallPair {pc} {dst} (fetch {pc} 16) (fetch {dst} {words}) k s f l x y r t g m"
        call = "OneCallPair"
        acc = "out.base.acc"
        leaf = "operation " + top["operation"]
        path = f"""pair-path p a id {values} ({leaf}) (int u8 (pos out.base.acc))
            main-at (open-child p id {values}{op} leaf-at) (calls (context p) (context p))"""
    else:
        values = str(arg)
        parse = f"parse-main {ident} {arg} omega omega"
        fn = f"main-fn {ident} {arg}"
        state_args = "s k f l x b"
        machine = f"runCall {pc} {dst} (fetch {pc} 15) (fetch {dst} 17) k s f l x b g m"
        call = "OneCall"
        acc = "out.acc"
        leaf = f'fn {str(child["minus"]).lower()} {child["literal"]}'
        path = f"""one-path p a id {arg} {str(child["minus"]).lower()} {child["literal"]}
            (int u8 (pos out.acc)) main-at leaf-at (calls (context p) (context p))"""
    fuel = 10 if top.get("twice") else 7
    initial = "256 " + "0 " * (len(state_args.split()) - 1) + "false (λ _. 0) omega omega"
    lookups = f"""(p : Program) →
    p.functions (identifier 4) ≡ some ({fn}) →
    p.functions {ident} ≡ some ({leaf}) →"""
    domain = f"""({state_args} : ℕ) → (g : Bool) → (m : Store) →
    s < 2 ^ 63 → k + {top["stack_bytes"]} ≤ s →
    let out = {machine} in"""
    proof = checked_body("entry", pos, fn, "entry-agreement.1.1", parse)
    if top.get("twice"):
        proof += f"""
pub typed-entry : {domain}
    Consecutive (decoded (body {pos})) (decoded (body {dest}))
        {ident} {arg} {str(child["minus"]).lower()} {child["literal"]} {acc}
typed-entry {state_args} g m low room =
    rw (parsed-entry.1, parsed-{i}.1) (entry-agreement.1.8 {state_args} g m low room)
"""
    else:
        proof += f"""
pub typed-entry : {domain}
    (ctx d : Context) → {call} ctx d (decoded (body {pos})) (decoded (body {dest}))
        {ident} {values} (int u8 (pos {acc}))
typed-entry {state_args} g m low room ctx d =
    rw (parsed-entry.1, parsed-{i}.1) (entry-agreement.1.8 {state_args} g m low room ctx d)
"""
    return proof + f"""
pub program-outcomes : Outcomes decoded groups {pc} {dst}{op}
program-outcomes = entry-outcomes decoded parsed-entry.1 parsed-{i}.1

abbrev pub selected-program : Program
selected-program = linked decoded

pub checked-start : {domain}
    Endings selected-program (identifier 4) (returned (int u8 (pos {acc})))
checked-start {state_args} g m low room =
    let out = {machine} in
    subst (λ p. Endings p (identifier 4) (returned (int u8 (pos {acc}))))
        (sym (same decoded))
        (program-outcomes program loaded.1 loaded.0 loaded.2 {state_args} g m low room)

pub entry-value : {domain}
    {acc} ≡ {answer}
entry-value {state_args} g m low room =
    ap (λ out. {acc}) (entry-agreement.1.3 {state_args} g m low room{safety})

-- Use one admissible ARM64 state to exhibit the abstract program outcomes.
-- entry-value and checked-start above quantify over all admissible states.
pub concrete-start : (backed groups ≡ true) ×
    Endings selected-program (identifier 4) (returned (int u8 (pos {answer})))
concrete-start = (proved-replay,
    subst (λ v. Endings selected-program (identifier 4) (returned (int u8 (pos v))))
        (entry-value {initial}) (checked-start {initial}))

-- Only these two lookups are needed. Other functions, statics and the
-- external call table do not participate in this return path.
pub path-run : {lookups}
    {domain}
    Finishes p (int u8 (pos {acc})) {fuel} (new_thread (start-call (identifier 4)))
path-run p main-at leaf-at {state_args} g m low room =
    let a = identifier 4 in
    let id = identifier {dest} in
    let out = {machine} in
    let calls = entry-agreement.1.8 {state_args} g m low room in
    {path}

pub unique-run : {lookups}
    {domain}
    Unique p (identifier 4) (int u8 (pos {acc}))
unique-run p main-at leaf-at {state_args} g m low room =
    let out = {machine} in
    unique p (identifier 4) {fuel} (int u8 (pos {acc}))
        (path-run p main-at leaf-at {state_args} g m low room)

pub can-return : {lookups}
    CanReturn p (identifier 4) {answer}
can-return p main-at leaf-at =
    subst (CanReturn p (identifier 4)) (entry-value {initial})
        (possible p (identifier 4) _ {fuel} (path-run p main-at leaf-at {initial}))

-- All successful runs return this byte with an empty trace. The theorem
-- permits both nontermination and failure to reserve a stack frame.
pub known-result : {lookups}
    Unique p (identifier 4) (int u8 (pos {answer}))
known-result p main-at leaf-at =
    subst (λ v. Unique p (identifier 4) (int u8 (pos v)))
        (entry-value {initial}) (unique-run p main-at leaf-at {initial})

pub only-result : Unique selected-program (identifier 4) (int u8 (pos {answer}))
only-result =
    let p = bundle decoded program groups in
    let a = identifier 4 in
    let id = identifier {dest} in
    let main-at = lookup-at decoded program groups a {pos} ({fn})
        verified-index entry-evidence.1 entry-agreement.1.0 parsed-entry.1 in
    let leaf-at = lookup-at decoded program groups id {dest} ({leaf})
        verified-index entry-evidence.0.1 refl parsed-{i}.1 in
    subst (λ q. Unique q a (int u8 (pos {answer}))) (sym (same decoded))
        (known-result p main-at leaf-at)

-- W0 holds the observable status after the wrapper consumes X6.
pub signed-exit : (z : ℕ) (r c : Bank) (after : ℕ → Bank) (top limit : ℕ) (g : Bool) (m : Store) →
    Fits z → starts-equal top 0 ≡ false → Frames z r c top limit m → top < 2 ^ 63 →
    limit + {top["stack_bytes"]} ≤ top →
    let byte = exit-byte z r c after top limit g m in
    (backed groups ≡ true) × DataLayout z × (byte ≡ {answer}) ×
    Endings selected-program (identifier 4) (returned (int u8 (pos byte)))
signed-exit z r c after top limit g m fits nz frame low room =
    let path = through-wrapper z r c after top limit g m fits nz frame low room in
    (concrete-start.0, layout z fits, path.4, subst (λ v. Endings selected-program (identifier 4) (returned (int u8 (pos v))))
        (sym path.4) concrete-start.1)
"""


def typed(report):
    items = report["functions"]
    deps = "groups, verified-index, " + ", ".join(f"agreement-{i}" for i in range(len(items)))
    if "entry" in report:
        deps += ", entry-agreement, entry-outcomes, entry-evidence, through-wrapper, exit-byte, Frames"
        deps += ", Launch, status, installed, laid-out, sample-bank, sample-launch"
    text = f"""from Rattle.mir.specs.VLib use {deps}
from Rattle.mir.specs.VReplay use backed, backed-ok
"""
    if "entry" in report:
        text += """from Rattle.mir.specs.VCall use identifier
from Rattle.mir.specs.VBundle use linked, same
from Rattle.mir.specs.VStartup use Bank, Fits
from Rattle.mir.specs.VStartupData use DataLayout, layout
from Rattle.mir.specs.VIntegrity use checksum-ok
from Rattle.mir.specs.VMachine use image-ok, valid-image
from Rattle.mir.specs.VObjectCall use Resolved, resolved
from Rattle.mir.specs.VObjectChecks use Checks, checks
from Rattle.mir.specs.VParsed use Every, positions, AllDeclarations, declarations, all-parsed, all-declarations
from Prim.Native.Nat use ◌-◌
from native.Bool use eqb as starts-equal
from Rattle.mir.specs.VLoad use program, loaded
from Rattle.mir.specs.VResolve use Endings, context, start-call
from Rattle.mir.specs.VLookup use bundle, resolved as lookup-at
from Rattle.mir.specs.VUniqueInvariant use Finishes
from Rattle.mir.specs.VUniqueResults use Unique, unique
from Rattle.mir.specs.VExitClaim use CanReturn, possible
from RattleDenotation.Program use Program
from RattleMachine.Machine use returned
from RattleMachine.Thread use new_thread
from std.Path use subst, sym, refl
from std.Option use some
"""
        if report["entry"]["darwin_stack_suffix"]:
            text += """from Rattle.mir.specs.VLib use HelperEnv, helper-launch
from Rattle.mir.specs.VStartupHelper use result as helper-result, returned as helper-returned,
    top as helper-top, limit as helper-limit, Code as HelperCode, code as helper-code
"""
        if report["entry"].get("darwin_stack_policy"):
            text += """from Rattle.mir.specs.VStartupHelper use SizeOK
from Rattle.mir.specs.VStartupPrefix use Inputs, InputOK, required, frame, closing, HelperFrame, Returns
from Rattle.mir.specs.VStartupPolicy use FullCode, Copies, Services, accepted, request, policy-return
"""
            live = runpy.run_path(str(PORT / "M7-startup-live/live.py"))
            text += live["TYPED_IMPORTS"]
            saves = runpy.run_path(str(PORT / "M7-startup-saves/saves.py"))
            text += saves["TYPED_IMPORTS"]
        if report["entry"].get("object_layout"):
            text += """from Rattle.mir.specs.VObjectLayout use Loaded, load as load-text
"""
        if report["entry"].get("object_recipes"):
            text += """from Rattle.mir.specs.VObjectLayout use leaf-pc, caller-pc
from Rattle.mir.specs.VObjectRecipes use write-sites, sites, memory as recipe-memory, Rebased, rebase-loaded, after-binding
from Rattle.mir.specs.VStartupData use start as recipe-start
from Rattle.mir.specs.VDarwinMemory use Bytes as BytesAtLoad, load as read-at
"""
        if report["entry"].get("twice"):
            text += """from Rattle.mir.specs.VProgramTwice use Outcomes
from Rattle.mir.specs.VUniqueTwice use twice-path
from Rattle.mir.specs.VTwice use Consecutive
from Rattle.mir.specs.VTwo use runCall as runTwice
from Rattle.mir.specs.VTwoCalls use caller as main-twice
from Rattle.mir.specs.Probe use parse-main-twice
"""
        elif "CallPair" in families(report):
            text += f"""from Rattle.mir.specs.VProgramPair use Outcomes, open-child
from Rattle.mir.specs.VUniquePair use pair-path
from Rattle.mir.specs.VPaired use operation
from Rattle.mir.specs.Probe use parse-main-pair
from Rattle.mir.specs.CallPair use OneCall as OneCallPair, caller as main-pair
from Rattle.mir.specs.VLeaf{report["entry"]["runner"]} use runCall as runCallPair
"""
        else:
            text += """from Rattle.mir.specs.VProgram use Outcomes
from Rattle.mir.specs.VUniqueOne use one-path
"""
    if "Logical" in families(report):
        text += """from Rattle.mir.specs.Logical use fn as logical-fn
from Rattle.mir.specs.Probe use logical-ops
from Rattle.mir.specs.VLeafLogical use runLogical, fuel as logical-fuel
"""
    if "Compare" in families(report):
        text += """from Rattle.mir.specs.Compare use fn as compare-fn
from Rattle.mir.specs.Probe use compare-ops
from Rattle.mir.specs.VLeafCompare use runCompare, fuel as compare-fuel
from RattleLanguage.Value use bool
from native.Bool use eqb
"""
    if "Select" in families(report):
        text += """from Rattle.mir.specs.Select use fn as select-fn
from Rattle.mir.specs.Probe use select-ops
from Rattle.mir.specs.VLeafSelect use runSelect, fuel as select-fuel
"""
    text += (HERE/"Typed.antt").read_text()
    for i, item in enumerate(items):
        text += function(i, item)
    if "entry" in report:
        text += entry(report["entry"], items)
        text += (HERE / "Joined.antt").read_text().replace("RETURN_BYTE", str(report["entry"]["result"]))
        if report["entry"]["darwin_stack_suffix"]:
            text += (HERE / "Helper.antt").read_text()
        for flag, name in (("darwin_stack_policy", "Policy"), ("object_layout", "Loaded"),
                           ("object_recipes", "Rebased")):
            if report["entry"].get(flag):
                text += (HERE / f"{name}.antt").read_text()
        if report["entry"].get("darwin_stack_policy"):
            text += live["typed"]()
            text += saves["typed"]()
    return text


def inventory(units):
    return [{"file": u.path.name, "offset": u.offset, "size": len(u.data),
             "sha256": hashlib.sha256(u.data).hexdigest()} for u in units]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "work", "logic", "std", "inputs"):
        parser.add_argument("--" + name, required=name in ("compiler", "work"), type=lambda p: Path(p).resolve())
    entry_mode = parser.add_mutually_exclusive_group()
    entry_mode.add_argument("--validate-entry", action="store_true")
    entry_mode.add_argument("--validate-sequence", action="store_true",
                            help="check a sequence of direct calls and comparisons in main")
    parser.add_argument("--validate-crate", action="append", default=[], metavar="NAME",
                        help="require every function of a retained library in this verdict")
    parser.add_argument("--mutation", action="store_true")
    parser.add_argument("--proof-dir", type=Path)
    parser.add_argument("executable", type=Path)
    parser.add_argument("functions", nargs="*")
    a = parser.parse_args()
    options = []
    if a.inputs:
        if a.logic or a.std:
            parser.error("use --inputs or the pair --logic and --std")
        paths = a.inputs.read_text().splitlines()
        if len(paths) < 2 or not all(Path(p).is_absolute() for p in paths[:2]):
            parser.error("expected absolute paths for the checked logic and std")
        a.logic, a.std = map(Path, paths[:2])
        options = relink.parameters(paths[2:])
    if not a.logic or not a.std:
        parser.error("provide --logic and --std or --inputs")
    if not (a.logic / "sets").is_file() or not (a.std / "std.object.words").is_file():
        parser.error("missing logic or std proof inputs")
    a.artifacts = None
    a.work.mkdir()
    exe = a.executable.resolve(strict=True)
    base = a.work/"portable"
    base.mkdir()
    proof = a.proof_dir or exe.with_name(exe.name + ".build") / "prove"
    data = (proof / (exe.name + ".mir")).read_bytes()
    units = replay.load(proof)
    names, scope = crates.select(a.validate_crate, data, units, a.functions)
    if a.validate_sequence:
        tests = runpy.run_path(str(PORT / "M7-sequence-mir/sequence_mir.py"))["manifest"](data)
        targets = list(dict.fromkeys(t["name"] for t in tests["calls"]))
        if not names:
            names = targets
        if not set(targets).issubset(names):
            raise ValueError("sequence includes a call outside the validation scope")
    compiler_sha = hashlib.sha256(a.compiler.read_bytes()).hexdigest()
    check(base, exe, names, False, a.proof_dir, a.validate_entry, all_families=a.validate_sequence)
    report = json.loads((base/"report.json").read_text())
    if a.validate_sequence:
        report["sequence"] = tests
    if scope:
        report["crates"] = scope
    probe = denotation.probe(None, families(report))
    if report.get("entry", {}).get("twice"):
        probe = runpy.run_path(str(PORT / "M7-two-calls/two_calls.py"))["extend_probe"](probe)
    (a.work/"Probe.antt").write_text(probe)
    if hashlib.sha256(data).hexdigest() != report["verdict_sha256"]:
        raise ValueError("verdict changed before native checking")
    report["retained_units"] = inventory(units)
    report["relink"] = relink.reproduce(a.work, proof, a.compiler, exe, options)
    if report["relink"]["sha256"] != report["executable_sha256"]:
        raise ValueError("relinked image differs from the checked executable")

    # Freeze the certificate before compiling the dependencies. A long build
    # must not splice a later replay module into an earlier directory proof.
    pending = []
    source = denotation.grammar.COMPILER / "mir/specs/Lib.antt"
    checker = os.environ.get("ANTT", str(PORT.parents[1] / "build/cargo-mac/release/antt"))
    names = certificate(a.work, report, source, pending, data, proof, units, exe, checker)
    strict = canonical.verify(base, data, a.work, checker)
    if (strict["verdict_sha256"] != report["verdict_sha256"]
            or strict["functions"] != report["framed_functions"]
            or strict["declarations"] != report["framed_declarations"]):
        raise ValueError("strict shape checks and native parser coverage differ")
    report["wire_checks"] = strict
    print(f"Checked recursive MIR shapes in {strict['records']} records", flush=True)
    # Regenerate Program and every quotation with a private empty verdict
    # cache. Reusing the logic and crate proofs does not reuse Program.
    verdict = proof / (exe.name + ".mir")
    verifier = runpy.run_path(str(PORT / "M7-verdict-replay/replay_verdict.py"))
    verify = verifier["verify" if a.validate_entry else "verify_inventory"]
    fresh = verify(verdict, a.compiler, a.logic, checker, a.work, units=units)
    artifacts.match_replay(fresh, report, compiler_sha)
    report["verdict_replay"] = fresh
    print(f"Reproduced the verdict and {fresh['module_count']} generated proof modules", flush=True)

    def stage(_, work, root, args):
        if work != a.work or root != source:
            raise ValueError("unexpected MIR specification source")
        args.extend(pending)

    cache_path = os.environ.get("RATTLE_VALIDATION_CACHE")
    cache = Cache(cache_path) if cache_path else None
    denotation.grammar.run_contracts(a, stage, reject, cache=cache)
    if cache is not None:
        report["validation_dependencies"] = {"sha256": cache.identity, "reused": cache.reused}
    for name in ("Probe", "Internal.Grammar", *names):
        path = a.work / "mir.contracts.cache" / f"Rattle-mir-specs.{name}.oantt"
        if path.stat().st_size == 0:
            raise ValueError(f"missing native proof {name}")
    report["proof_artifacts"] = artifacts.inspect(a.work, report, proof / (exe.name + ".mir"), exe)
    for key, path in (("verdict", proof/(exe.name + ".mir")), ("executable", exe)):
        if hashlib.sha256(path.read_bytes()).hexdigest() != report[key + "_sha256"]:
            raise ValueError(f"{key} changed during checking")
    if inventory(replay.load(proof)) != report["retained_units"]:
        raise ValueError("retained proof units changed during native checking")
    if artifacts.verdict_modules(verdict, report.get("entry"), units) != report["verdict_modules"]:
        raise ValueError("retained verdict modules changed during checking")
    if artifacts.theorems(units) != report["verdict_replay"]["theorems"]:
        raise ValueError("crate proofs changed during checking")
    if relink.snapshot(proof) != report["relink"]["inputs"]:
        raise ValueError("link inputs changed during native checking")
    if hashlib.sha256(a.compiler.read_bytes()).hexdigest() != compiler_sha:
        raise ValueError("compiler changed during native checking")
    report["native_compiler_sha256"] = compiler_sha
    report["native_mutations_rejected"] = (
        1 + int(a.validate_entry) + int(bool(scope)) if a.mutation else 0)
    if a.validate_entry:
        report["program_outcomes"] = ("RattleContracts.program_of, modeled static placement, "
                                      "MayEnd return and stack exhaustion, unique silent return "
                                      "and the LC_MAIN wrapper status byte")
        report["entry_relocations"] = "Branch26 from retained objects to the direct call and both stack guards"
    report["native_decoder"] = "Rattle.mir.specs.Internal.Grammar.function + Items.function_of"
    (a.work/"report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Checked the verdict against {len(units)} retained proof units")
    print(f"Checked native MIR framing for {report['framed_functions']} functions"
          f" and {report['framed_declarations']} declarations")
    print("Reproduced the complete signed image with freshly compiled Darwin objects")
    for crate in scope:
        print(f"Validated all {len(crate['positions'])} surviving functions in {crate['name']}")
    if a.validate_sequence:
        print(f"Checked {len(tests['calls'])} calls in main and its return byte {tests['success']}")
    print(f"Native MIR grammar and signed ARM64 execution agree for {len(report['functions'])} selected function(s)"
          + (" and the entry call" if a.validate_entry else ""))


def rejected_at(output, path, source, theorem):
    """Require the native diagnostic to point inside the intended declaration."""
    lines = source.splitlines()
    start = next((i for i, line in enumerate(lines, 1)
                  if line.startswith("pub " + theorem + " :")), None)
    if start is None:
        return False
    end = next((i for i, line in enumerate(lines[start:], start + 1)
                if line and not line.startswith((" ", "--", theorem + " "))), len(lines) + 1)
    # A multiline proof can fail on a line containing only the failing term.
    # Do not accept an unrelated diagnostic elsewhere in the same module.
    for name, line in re.findall(r"^\s*--> (.+):(\d+):\d+\s*$", output, re.M):
        if name in (str(path), path.name) and start <= int(line) < end:
            return True
    return False


def reject_one(work, command, path, wrong, theorem, label):
    original = path.read_text()
    try:
        if wrong == original:
            raise ValueError(f"no mutation target for {theorem}")
        path.write_text(wrong)
        p = subprocess.run(command, cwd=work, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if p.returncode <= 0 or "error:" not in p.stdout or not rejected_at(p.stdout, path, wrong, theorem):
            raise ValueError(f"expected a proof rejection at {theorem}\n" + p.stdout[:1600])
        print("Rejected", label, flush=True)
    finally:
        path.write_text(original)


def reject(work, command):
    path = work / "VTyped.antt"
    text = path.read_text()
    wrong = re.sub(r"decoded \(body (\d+)\)", lambda m: f"decoded (body {int(m[1]) + 1})",
                   text, count=1)
    reject_one(work, command, path, wrong, "typed-0", "a one-byte offset in the typed MIR body")
    if "pub entry-value :" in text:
        wrong = re.sub(r"(out(?:\.base)?\.acc ≡ )(\d+)(\nentry-value )",
                       lambda m: m[1] + str(int(m[2]) ^ 1) + m[3], text, count=1)
        reject_one(work, command, path, wrong, "entry-value", "a changed entry return value")
    path = work / "VCrates.antt"
    if path.exists():
        text = path.read_text()
        layers = re.search(r"^pub crate-0 : Covers (\[[^\]]+\] \[[^\]]+\])", text, re.M)[1]
        wrong = text + f"""
pub omitted : Covers {layers} []
omitted = (verified-sum, proved-replay, refl, refl, refl, refl, tt)
"""
        reject_one(work, command, path, wrong, "omitted", "a crate certificate with no functions")


if __name__ == "__main__":
    main()
