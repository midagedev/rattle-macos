#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""wrong.py: changes that have to be refused, and where; and the alarm in Alarm.antt.

    ANTT=... PROJECT=<a folder whose antt-project.json mounts this crate as Rattle.arm64_darwin> wrong.py [NAME...]

PROJECT/src gets a copy of the specs and lemmas. See ../README.md for how to make it."""
import os, re, shutil, subprocess, sys
sys.dont_write_bytecode = True
here = os.path.dirname(os.path.realpath(__file__)); crate = os.path.dirname(here)
antt, project = os.environ["ANTT"], os.path.realpath(os.environ["PROJECT"]); src = f"{project}/src"
S, D, M = "specs/System.antt", "specs/Dyld.antt", "specs/MachO.antt"
W, LC, LF = "specs/Writing.antt", "lemmas/Commands.antt", "lemmas/Fixups.antt"
LP, LO, LL = "lemmas/Parsing.antt", "lemmas/Loading.antt", "lemmas/Linked.antt"
LT = "lemmas/Start.antt"
LM, LG, LB = "lemmas/Entering.antt", "lemmas/Calling.antt", "lemmas/Binding.antt"
LS, LE = "lemmas/System.antt", "lemmas/Example.antt"

# file changed, old text, new text, file checked, the declaration that has to be refused
wrong = {
    "a trap that is a NOP": (S, "break_word = 0xD4200020", "break_word = 0xD503201F", LS, "traps"),
    "the wrong trap panics": (S, "HasWord image registers.pc 0\n", "HasWord image registers.pc break_word\n", LS, "is_darwin"),
    "a kernel that ignores the fourth byte": (LS, "\n    && byte_is image address word 3", "", LS, "one_word"),
    "a call that asks for anything": (S, "→ service_for call (argument registers) ≡ some service\n      → kernel.service_at",
                                      "→ kernel.service_at", LS, "is_darwin"),
    "a return that keeps PC": (S, "after.pc ≡ before.x 30 % 2 ^ 64", "after.pc ≡ before.pc", LE, "gets_pages"),
    "flags of another mmap": (S, "(int (x 3)) 0x1002", "(int (x 3)) 0x1001", LE, "asks_for_pages"),
    "two calls with one name": (S, "115, 95, 97, 108, 108 ]", "115, 95, 97, 110, 121 ]", LE, "found_call"),
    "libSystem in the program's code": (LE, "example_address name = 2 ^ 40 +", "example_address name = 2 ^ 32 + 2 ^ 14 - 4 * 6632 +", LE, "are_outside"),
    "pages that aren't whole": (LE, "[ 2 ^ 42 ]", "[ 2 ^ 42 + 4096 ]", LE, "gets_pages"),
    "SP not at 16": (LE, "2 ^ 41 + 2 ^ 20;", "2 ^ 41 + 2 ^ 20 + 8;", LE, "asks_for_pages"),
    "no room for libSystem": (S, "library_room = 2 ^ 16", "library_room = 2 ^ 21", LE, "asks_for_pages"),
    "one command too few": (W, "0, 2, 15, 776", "0, 2, 14, 776", LP, "parses"),
    "a name one byte off": (W, "(1 + 512 * at) ∷", "(1 + 512 * (at + 1)) ∷", LF, "finds_chain"),
    "a pointer that skips one": (W, "2 ^ 63 + 2 ^ 52 + index", "2 ^ 63 + 2 ^ 53 + index", LF, "finds_chain"),
    "a table that isn't read-only later": (W, " 0x10\n", " 0\n", LC, "finds_segments"),
    "code that may be written": (W, "(plan.variables - plan.text) 5 0", "(plan.variables - plan.text) 7 0", LP, "are_all_in_order"),
    "a stack size out of nowhere": (W, "stack = 0;", "stack = 8;", LP, "parses"),
    "a body that starts at 0": (W, "HasAt file page body", "HasAt file 0 body", LO, "file_byte"),
    "a pointer in the first page": (D, "let at = start + place_of it in", "let at = place_of it in", LO, "unchanged"),
    "ones after the file's bytes": (D, "(file.byte (s.offset + index)) 0", "(file.byte (s.offset + index)) 1", LO, "byte_of"),
    "alignment past a page": (LL, "layout.sizes.align ≤ page", "layout.sizes.align ≤ page + page", LL, "holds_body"),
    "an entry point elsewhere": (LL, "address_in layout (Runtime Start)", "address_in layout (Runtime Start) + 4", LL, "starts_at_start"),
    "start code that counts from a word too early": (LT, "0x100000B0", "0x10000090", LT, "by_words"),  # inside `start_runs`
    "start code that stores the wrong register": (LT, "0xF8000211", "0xF8000210", LT, "stores_start"),
    "start code with half the tables": (LT, "0xD2820011", "0xD2810011", LT, "takes_size"),
    "start code that skips a word of the settings": (LT, "0xF8008211", "0xF8010211", LT, "stores_size"),
    "settings a little too far below": (LT, "start + 44 < settings", "start < settings", LT, "lands"),
    "libSystem's room larger than the stack": (D, "process.stack.start + 2 ^ 16 ≤", "process.stack.start + 2 ^ 24 ≤", "lemmas/Loads.antt", "is_loaded"),
    "a relocation of the wrong word": (LM, "offset = 16; field", "offset = 12; field", LM, "filled_in"),
    "a stack without its return address": (LM, "0xF8000090", "0xD503201F", LM, "calls"),
    "a return address a word early": (LM, "0x100000F0", "0x100000D0", LM, "calls"),
    "_exit kept where main may write": (LM, "0xF840020D", "0xF840020B", LM, "reads_leave"),
    "a stack limit a page higher": (LM, "0xD2820211", "0xD2840211", LM, "sets_stack"),
    "SP that isn't put back": (LM, "0x9100019F", "0xD503201F", LM, "leaves"),
    "a jump to X12": (LM, "0xD61F01A0,", "0xD61F0180,", LM, "leaves"),
    "a stack that isn't at 16": (LG, "top = room + 61432", "top = room + 61440", LG, "is_entry"),
    "a status in X1": (LG, "now.registers.x 0 % 256", "now.registers.x 1 % 256", LG, "has_ended"),
    "main given another way back": (LG, "is_back : now.registers.pc ≡ back", "is_back : now.registers.pc ≡ back + 4", LG, "has_ended"),
    "a status with more than its byte": (LG, "now.registers.x 0 % 256 ≡ code", "now.registers.x 0 % 65536 ≡ code", LG, "has_ended"),
    "the import after": (LB, "≡ process.address_of (get_or plan.imports k default)", "≡ process.address_of (get_or plan.imports (suc k) default)", LB, "is_bound"),
}
controls = {"a comment": (S, "-- `BRK #1`.", "-- `BRK #1`!", LE)}
alarms = ["is_loaded", "is_darwin", "has_library", "is_written", "holds_body", "is_plan", "is_given"]; rings = ["finds_one"]

def lay(change=None):
    for kind, to in (("specs", "specs"), ("lemmas", "specs/Lemmas")):
        for at, _, names in os.walk(f"{crate}/{kind}"):
            for name in names:
                path = os.path.join(at, name); rel = os.path.relpath(path, crate)
                own = os.path.relpath(path, f"{crate}/{kind}")
                out = f"{src}/specs.antt" if rel == "specs/Lib.antt" else f"{src}/{to}/{own}"
                text = open(path).read()
                if change and change[0] == rel:
                    if text.count(change[1]) < 1: sys.exit(f"not found in {rel}: {change[1]!r}")
                    text = text.replace(change[1], change[2])
                os.makedirs(os.path.dirname(out), exist_ok=True)
                if not os.path.exists(out) or open(out).read() != text: open(out, "w").write(text)

def check(rel):
    path = rel.replace("lemmas/", "specs/Lemmas/")
    r = subprocess.run([antt, "check", "-j", "1", f"src/{path}"], cwd=project, capture_output=True, text=True)
    text = r.stdout + r.stderr
    return r.returncode, text

def refused(text, path):
    """The declarations of this file with an error, and not merely those that rest on one."""
    lines = open(f"{src}/{path.replace('lemmas/', 'specs/Lemmas/')}").read().split("\n"); found = []
    for m in re.finditer(r"^\S*?([\w.-]+\.antt):(\d+):\d+: (?!warning|note|DependsOn)", text, re.M):
        if not path.endswith("/" + m[1]) and path != m[1]: continue
        for n in range(int(m[2]) - 1, -1, -1):
            w = re.match(r"\s*(?:pub |abbrev |unfoldable )*([\w-]+)(?: \{.*\})? :(?: |$)", lines[n])
            if w and not lines[n].lstrip().startswith(("(", "→", "let")): found.append(w[1]); break
    return found

def main():
    wanted = sys.argv[1:]; bad = 0
    for name, (path, old, *_) in {**wrong, **controls}.items():
        if old not in open(f"{crate}/{path}").read(): sys.exit(f"{name}: not found in {path}: {old!r}")
    try:
        for name, (path, old, new, checked, step) in wrong.items():
            if wanted and name not in wanted: continue
            lay((path, old, new)); code, text = check(checked); at = refused(text, checked)
            ok = code == 1 and at[:1] == [step]
            print(f"{'refused' if ok else 'WRONG'}: {name}: at {', '.join(dict.fromkeys(at)) or f'nothing (exit {code})'}", flush=True)
            if not ok: bad += 1; print(text[:1500])
        for name, (path, old, new, checked) in controls.items():
            if wanted: continue
            lay((path, old, new)); code, text = check(checked)
            print(f"{'accepted' if code == 0 else 'WRONG'}: {name}", flush=True); bad += code != 0
        if not wanted:
            lay(); shutil.copy(f"{here}/Alarm.antt", f"{src}/specs/Lemmas/Alarm.antt")
            open(f"{src}/specs/Lemmas.antt", "a").write("pub mod Alarm\n")
            code, text = check("lemmas/Alarm.antt"); at = set(refused(text, "lemmas/Alarm.antt"))
            for name in alarms: print(f"{'silent' if name in at else 'ALARM'}: {name}"); bad += name not in at
            for name in rings: 
                # Everything else in the file was admitted, so this was too.
                ok = name not in at and re.search(rf"Alarm\.antt: [1-9]\d* declaration\(s\) admitted, {len(alarms)} rejected", text)
                print(f"{'rings' if ok else 'BROKEN'}: {name}"); bad += not ok
    finally:
        lay()
        if os.path.exists(f"{src}/specs/Lemmas/Alarm.antt"): os.remove(f"{src}/specs/Lemmas/Alarm.antt")
    sys.exit(bad != 0)

if __name__ == "__main__": main()
