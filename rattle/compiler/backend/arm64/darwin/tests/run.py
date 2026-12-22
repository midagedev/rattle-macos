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

def start_words(gap):
    """The start code of `lemmas/Start.antt`, without its last word."""
    return normal(f"""from Prim.Native.Nat use ℕ
from Rattle.arm64_darwin.specs.Lemmas.Start use start_words
from std.List use List

there : List ℕ
there = start_words {gap}
""", ["there"])[0][:-1]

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

def make(at, name, code, imports, changes=()):
    text, variables, zeros, end = 2 * PAGE, 3 * PAGE, 4 * PAGE, 6 * PAGE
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
    # The settings are a page of zeros, 3 pages after the code. Then: _exit(the first word - its address + the second / 4096).
    start = words(*start_words(3 * PAGE - 20), 0xF9400200, 0xCB100000, 0xF9400601, 0xD34CFC21, 0x8B010000,
                  adr(16, table - 60), 0xF9400210, 0xD61F0200)
    bad = 0
    with tempfile.TemporaryDirectory() as at:
        cases = [("leave", leave, ["__exit"], (), (42, b"")), ("say", say, ["__exit", "_write"], (), (8, b"variable")),
                 ("start", start, ["__exit"], (), (129, b"")), ("changed code", leave, ["__exit"], [(2 * PAGE + 8, words(0xD2800560))], (43, b"")),
                 ("unknown function", leave, ["__exiu"], (), None), ("no pointers", leave, ["__exit"], [(4 * PAGE, bytes(8))], None)]
        for name, code, imports, changes, want in cases:
            path = make(at, name.replace(" ", "_"), code, imports, changes)
            r = subprocess.run([path], capture_output=True, timeout=20); got = (r.returncode, r.stdout)
            ok = got == want if want else r.returncode < 0
            print(f"{'as expected' if ok else 'WRONG'}: {name}: exit {r.returncode}, output {r.stdout!r}"); bad += not ok
            if not ok: print(r.stderr.decode()[:800])
            if name == "say" and sys.argv[1:2] == ["--keep"]: shutil.copy(path, sys.argv[2])
    sys.exit(bad != 0)

if __name__ == "__main__": main()
