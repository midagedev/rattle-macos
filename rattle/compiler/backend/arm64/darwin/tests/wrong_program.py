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
Y = "specs/System.antt"

# file changed, old text, new text, the declaration that has to be refused
wrong = {
    "tables twice as large": (S, "can.tables ≡ 4096", "can.tables ≡ 8192", "begins"),
    "an entry point after the first word": (S, "now.registers.pc ≡ entry\n", "now.registers.pc ≡ entry + 4\n", "begins"),
    "main at another symbol": (S, "main_at = address_in image main_symbol", "main_at = address_in image room_symbol", "has_distances"),
    "a stack that isn't in the room": (S, "stored 8 (room_at + 61432) back told", "stored 8 (room_at + 61440) back told", "ready_is_as_written"),
    "leaving from main's first word": (S, "now.registers.pc ≡ back\n", "now.registers.pc ≡ main_at\n", "ends_at_exit"),
    "a function that isn't there": (W, "main_program.functions 0 ≡", "main_program.functions 1 ≡", "is_whole_program"),
    "thread locals somewhere else": (W, "first_local = room_there + 61440", "first_local = room_there + 61448", "runs_main"),
    "a stack of another size": (W, "stack = range room_there 61440", "stack = range room_there 61456", "runs_main"),
    "another status": (W, "≡ some (ends_process (exited code)))", "≡ some (ends_process (exited (code + 1))))", "runs_main"),
    "an address after _exit's": (W, "leave = the_process.address_of (symbol_of exits)", "leave = the_process.address_of (symbol_of exits) + 4", "has_leave"),
    "libSystem without its room": (Y, "library_room = 2 ^ 16", "library_room = 2 ^ 23", "runs_main"),
    "a return with another value": (W, "is_answer : exit.result ≡ int u8 (pos answer)", "is_answer : exit.result ≡ int u8 (pos 43)", "has_an_end"),
    "the rights of another item": (W, "may_set 1 room_item", "may_set 0 room_item", "is_whole_program"),
    "less room for the tables": (W, "tables = space;", "tables = 4095;", "can_start"),
    "settings from another slot": (W, "main_code is_compiled.0 settings_slot;", "main_code is_compiled.0 262;", "can_start"),
    "a name that isn't one": (W, "95, 95, 101", "0, 95, 101", "the_image"),
    "a slide of half a page": (W, "IsWhole 0 refl", "IsWhole 8192 refl", "a_whole_program"),
    "a proof left out": (W, "has_function = refl;", "has_function = ?left_out;", "is_whole_program"),
    "a table past the last": (L, "ltb index 256", "ltb index 257", "may_use"),
    "two items with one symbol": (L, "start_item = unnamed (Runtime Start)", "start_item = unnamed (Runtime Settings)", "are_distinct"),
    "a program without a room": (L, "start_item ∷ room_item ∷ Slotted", "start_item ∷ Slotted", "number_of_items"),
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

for name, (path, old, *_) in {**wrong, **controls}.items():
    if old not in open(f"{crate}/{path}").read(): sys.exit(f"{name}: not found in {path}: {old!r}")
bad = 0; names = sys.argv[1:] or [*controls, *wrong]
try:
    for name in names:
        change = controls.get(name) or wrong[name]; lay(change); code, text = check()
        if name in controls: good = code == 0; said = "accepted" if good else "REFUSED"
        else: found = refused(text); good = code != 0 and change[3] in found; said = f"refused in {', '.join(found)}" if code else "ACCEPTED"
        bad += not good; print(f"{'ok ' if good else 'BAD'} {name}: {said}", flush=True)
finally: lay()
sys.exit(bad > 0)
