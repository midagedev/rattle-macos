#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""wrong_program.py: like wrong.py, for the whole program, which needs `arm64_witness` and so prove.py.

    TREE=<the tree that prove.py stands in> RATTLE=... OUT=... wrong_program.py [NAME...]

The folder compiler/backend/arm64/darwin in TREE is changed, and put back at the end."""
import os, re, shutil, subprocess, sys
sys.dont_write_bytecode = True
crate = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
arm64 = os.path.realpath(os.environ["TREE"]) + "/rattle/compiler/backend/arm64"; there = arm64 + "/darwin"
if there == crate: sys.exit("TREE has to be a copy")
W, L, S = "lemmas/Witness.antt", "lemmas/Slots.antt", "lemmas/Starts.antt"

# file changed, old text, new text, the declaration that has to be refused
wrong = {
    "tables twice as large": (S, "can.tables ≡ 4096", "can.tables ≡ 8192", "starts_program"),
    "an entry point after the first word": (S, "now.registers.pc ≡ entry\n", "now.registers.pc ≡ entry + 4\n", "starts_program"),
    "arriving a word early": (W, "(Runtime Start) + 40)", "(Runtime Start) + 36)", "is_whole_program"),
    "the rights of another item": (W, "is_low 1 (at_slot", "is_low 0 (at_slot", "is_whole_program"),
    "less room for the tables": (W, "tables = space;", "tables = 4095;", "can_start"),
    "settings from another slot": (W, "add_checked_code is_compiled.0 settings_slot;", "add_checked_code is_compiled.0 262;", "can_start"),
    "a function that isn't there": (W, "sample_program.functions 0 ≡", "sample_program.functions 1 ≡", "is_whole_program"),
    "a name that isn't one": (W, "95, 95, 101", "0, 95, 101", "the_image"),
    "a slide of half a page": (W, "IsWhole 0 refl", "IsWhole 8192 refl", "a_whole_program"),
    "a proof left out": (W, "has_function = refl;", "has_function = ?left_out;", "is_whole_program"),
    "a table past the last": (L, "ltb index 256", "ltb index 257", "may_use"),
    "two items with one symbol": (L, "start_item = unnamed (Runtime Start)", "start_item = unnamed (Runtime Settings)", "are_distinct"),
    "a program without start code": (L, "definitions = start_item ∷ Slotted;", "definitions = Slotted;", "number_of_items"),
}
controls = {"a comment": (W, "-- Nothing is left to assume.", "-- Nothing is left to assume!")}

def lay(change=None):
    shutil.rmtree(there, ignore_errors=True); shutil.copytree(crate, there)
    if change:
        path = f"{there}/{change[0]}"; text = open(path).read()
        if change[1] not in text: sys.exit(f"not found in {change[0]}: {change[1]!r}")
        open(path, "w").write(text.replace(change[1], change[2]))

def check():
    env = {**os.environ, "ONLY": "1", "SHOW": "100000"}
    r = subprocess.run([sys.executable, "-B", "prove.py", "contracts", "arm64_darwin"], cwd=arm64, env=env, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr

def refused(text):
    found = []
    for m in re.finditer(r"--> \S*/darwin/(\S+?\.antt):(\d+):", text):
        lines = open(f"{there}/{m[1]}").read().split("\n")
        for n in range(int(m[2]) - 1, -1, -1):
            w = re.match(r"\s*(?:pub |abbrev |unfoldable )*([\w-]+)(?: \{.*\})? :(?: |$)", lines[n])
            if w and not lines[n].lstrip().startswith(("(", "→", "let")): found.append(w[1]); break
    return sorted(set(found))

bad = 0; names = sys.argv[1:] or [*controls, *wrong]
try:
    for name in names:
        change = controls.get(name) or wrong[name]; lay(change); code, text = check()
        if name in controls: good = code == 0; said = "accepted" if good else "REFUSED"
        else: found = refused(text); good = code != 0 and change[3] in found; said = f"refused in {', '.join(found)}" if code else "ACCEPTED"
        bad += not good; print(f"{'ok ' if good else 'BAD'} {name}: {said}", flush=True)
finally: lay()
sys.exit(bad > 0)
