#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""run.py: makes a small program by `Writing.antt`, and runs it on this Mac.

    ANTT=... PROJECT=<as for wrong.py> run.py [--keep FILE]

`antt nf` computes the headers, the table and the names. The code calls `_exit` or `write` by way of the table, so
it only works if macOS puts the segments and the pointers where the model says. The signature is made here: it's the
one part that the model leaves open. The last runs are of files with one thing wrong."""
import hashlib, os, re, shutil, struct, subprocess, sys, tempfile
sys.dont_write_bytecode = True
antt, project = os.environ["ANTT"], os.path.realpath(os.environ["PROJECT"])
PAGE = 16384
LOCALS = 3 * PAGE  # the first thread local, from the code

def signature(data, name=b"small"):
    """From roscopeco/rattle da0d20e22, `macho.rt`: a directory with a hash of each 4 KiB."""
    pieces = [data[i:i + 4096] for i in range(0, len(data), 4096)]; hashes = 88 + len(name) + 1
    whole = 20 + hashes + 32 * len(pieces)
    out = struct.pack(">5I", 0xFADE0CC0, whole, 1, 0, 20)
    out += struct.pack(">9I", 0xFADE0C02, whole - 20, 0x20400, 0x20002, hashes, 88, 0, len(pieces), len(data))
    out += bytes([32, 2, 0, 12]) + bytes(16) + struct.pack(">4Q", 0, 0, PAGE, 1) + name + b"\0"
    return out + b"".join(hashlib.sha256(p).digest() for p in pieces)

def normal(text, names):
    """What these lists of numbers are, by AnTT."""
    path = f"{project}/src/specs/Lemmas/Small.antt"; index = f"{project}/src/specs/Lemmas.antt"; old = open(index).read()
    try:
        open(path, "w").write(text); open(index, "a").write("pub mod Small\n")
        out = []
        for name in names:
            r = subprocess.run([antt, "nf", path, name], cwd=project, capture_output=True, text=True)
            if r.returncode: sys.exit(r.stdout + r.stderr)
            out.append([int(n) for n in re.findall(r"\b\d+\b", r.stdout)])
        return out
    finally: os.remove(path); open(index, "w").write(old)

def start_words(settings, table, room, main):
    """The start code of `lemmas/Entering.antt`. Each place counts from the code's first byte."""
    return normal(f"""from Prim.Native.Nat use ℕ
from Rattle.arm64_darwin.specs.Lemmas.Entering use enter_words
from Rattle.arm64_darwin.specs.Lemmas.Start use start_words
from std.List use List

there : List ℕ
there = start_words {settings - 20} (enter_words {table - 64} {room - 88} {LOCALS - 132} {main - 164})
""", ["there"])[0]

def computed(imports, code, plan):
    """The three parts of the file."""
    names = ", ".join("[ " + ", ".join(map(str, n.encode())) + " ]" for n in imports)
    text = f"""from Rattle.arm64_darwin.specs.Writing use Plan, headers_of, links_of, longs, table_words
from Rattle.base.specs.Text use Bytes
from std.List use [], ◌∷◌

abbrev plan : Plan
plan = record {{ {' '.join(f'{k} = {v};' for k, v in plan.items())} imports = [ {names} ]; }}

headers : Bytes
headers = headers_of plan

links : Bytes
links = links_of plan

table : Bytes
table = longs (table_words 0 plan.imports)
"""
    return [bytes(part) for part in normal(text, ("headers", "links", "table"))]

def make(at, name, code, imports, changes=(), end=6 * PAGE):
    text, variables, zeros = 2 * PAGE, 3 * PAGE, 4 * PAGE
    plan = dict(text=text, variables=variables, zeros=zeros, end=end, entry=text, signature=0, signature_size=0, links_size=PAGE)
    links = len(computed(imports, code, plan)[1])
    plan["signature"] = zeros + PAGE + (links + 15) // 16 * 16
    plan["signature_size"] = len(signature(bytes(plan["signature"])))
    headers, links, table = computed(imports, code, plan)
    data = bytearray(plan["signature"])
    for where, part in ((0, headers), (text, code), (variables, b"variable"), (zeros, table), (zeros + PAGE, links)):
        data[where:where + len(part)] = part
    for where, part in changes: data[where:where + len(part)] = part
    data += signature(bytes(data)); path = f"{at}/{name}"; open(path, "wb").write(data); os.chmod(path, 0o755)
    return path

def words(*all): return struct.pack(f"<{len(all)}I", *all)
def adr(d, distance): return 0x10000000 | (distance & 3) << 29 | (distance >> 2 & 0x7FFFF) << 5 | d

def main():
    table = 4 * PAGE  # from the code
    leave = words(adr(16, table), 0xF9400210, 0xD2800540, 0xD61F0200)  # ADR X16; LDR X16, [X16]; MOV X0, #42; BR X16
    say = words(adr(16, table), 0xF9400610, adr(1, PAGE - 8), 0xD2800020, 0xD2800102, 0xD63F0200,  # write(1, variables, 8)
                0xAA0003F3, adr(16, table - 28), 0xF9400210, adr(9, 3 * PAGE - 36), 0xF9400129, 0x8B090260, 0xD61F0200)
    # The last part: _exit(the count + a word past the file's bytes, which has to be 0).
    # `main` by the compiler's convention: X4 has the address to return to, and the result goes in X0. The room is the
    # first of the zeros, 4 pages after the code, and there the files with a `main` have 6 more pages of them.
    room, settings, begin = 4 * PAGE, 3 * PAGE, 172
    def started(main): return words(*start_words(settings, 8 * PAGE, room, begin), *main)
    back = [0xF8408490, 0xD61F0200]  # LDR X16, [X4], #8; BR X16
    plain = started([0xD2800540, *back])  # MOV X0, #42
    # It uses its stack down to the limit in X15, fills the registers that it needn't keep, and gives 300 % 256.
    busy = started([0xAA0403E9, 0xF81F8D3F, 0xEB0F013F, 0x54FFFFC8, *[0xAA3F03E0 | r for r in (1, 2, 6, 7, 8, 10, 11, 17)], 0xD2802580, *back])
    # X15 - the room is 4112, X4 % 16 is 8, and X14 + the address of the first local is the room + 61440.
    given = started([adr(9, room - begin), 0xCB0901E0, 0xD344FC00, 0x92400C8A, 0x8B0A0000, adr(11, LOCALS - begin - 20),
                     0x8B0B01CB, 0xCB09016B, 0xD34CFD6B, 0x8B0B0000, *back])
    # The settings that the start code wrote: the first word - its address, and the second / 4096.
    told = started([adr(9, settings - begin), 0xF9400120, 0xCB090000, 0xF9400521, 0xD34CFC21, 0x8B010000, *back])
    above = words(0x910003E9, 0x910083EA, 0xCB090140, 0x9100019F & ~0x3E0 | 9 << 5, adr(16, table - 16), 0xF9400210, 0xD61F0200)  # SP + 32 - SP
    bad = 0
    with tempfile.TemporaryDirectory() as at:
        cases = [("leave", leave, ["__exit"], (), (42, b"")), ("say", say, ["__exit", "_write"], (), (8, b"variable")),
                 ("the stack pointer", above, ["__exit"], (), (32, b"")),
                 ("main", plain, ["__exit"], (), (42, b"")), ("a busy main", busy, ["__exit"], (), (44, b"")),
                 ("what main is given", given, ["__exit"], (), ((257 + 8 + 15) % 256, b"")), ("what main is told", told, ["__exit"], (), (129, b"")),
                 ("changed code", leave, ["__exit"], [(2 * PAGE + 8, words(0xD2800560))], (43, b"")),
                 ("unknown function", leave, ["__exiu"], (), None), ("no pointers", leave, ["__exit"], [(4 * PAGE, bytes(8))], None)]
        for name, code, imports, changes, want in cases:
            path = make(at, name.replace(" ", "_"), code, imports, changes, 10 * PAGE if "main" in name else 6 * PAGE)
            r = subprocess.run([path], capture_output=True, timeout=20); got = (r.returncode, r.stdout)
            ok = got == want if want else r.returncode < 0
            print(f"{'as expected' if ok else 'WRONG'}: {name}: exit {r.returncode}, output {r.stdout!r}"); bad += not ok
            if not ok: print(r.stderr.decode()[:800])
            if name == "say" and sys.argv[1:2] == ["--keep"]: shutil.copy(path, sys.argv[2])
    sys.exit(bad != 0)

if __name__ == "__main__": main()
