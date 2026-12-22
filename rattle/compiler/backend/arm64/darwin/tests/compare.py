#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""compare.py: `parse` against Apple's own tools, on executables that Apple's linker made.

    ANTT=... RATTLE=<folder with rattle/> ARM64=<folder of the Arm64 model> compare.py

Each program is built and run. `antt nf` computes `parse` of its bytes, and the segments, the entry point and the
pointers have to be those that `otool -l` and `dyld_info -fixups` print. Programs that the model refuses, though
macOS runs them, are listed with the reason."""
import json, os, re, subprocess, sys, tempfile
sys.dont_write_bytecode = True
here = os.path.dirname(os.path.realpath(__file__)); antt = os.environ["ANTT"]
rattle = os.path.realpath(os.environ["RATTLE"]); model = os.path.realpath(os.environ["ARM64"])

programs = {
    "empty": ("int main(void) { return 7; }", 7, []),
    "calls": ('#include <unistd.h>\nint main(void) { return write(1, "hi\\n", 3); }', 3, []),
    # Rebases: a constant and a variable that point into the image, one of them past a page's start.
    "points": ('#include <unistd.h>\nstatic char text[] = "abc"; static char *const at[] = {text, text + 1, text + 2};'
               'char pad[20000] = {1}; char **more = (char **)at; void *far = (void *)&_exit;'
               'int main(int c, char **v) { return *at[c] + (more[1] == at[1]) + (far != 0); }', 98 + 2, []),
    "stack": ("int main(void) { return 9; }", 9, ["-Wl,-stack_size,0x1000000"]),
}
refused = {
    "starts_early": ("static volatile int n; __attribute__((constructor)) static void f(void) { n = 5; } int main(void) { return n; }", 5,
                     "a function that runs before the entry point"),
    "local": ("_Thread_local int n = 4; int main(void) { return n; }", 4, "thread locals"),
}

def run(*args): return subprocess.run(args, check=True, capture_output=True, text=True).stdout

def build(at, name, source, flags=()):
    open(f"{at}/{name}.c", "w").write(source)
    # `-no_uuid` and `-e` aren't used: this is the default file of Apple's linker.
    run("clang", "-arch", "arm64", "-O1", "-Wno-everything", *flags, "-o", f"{at}/{name}", f"{at}/{name}.c")
    return f"{at}/{name}"

def chunks(data):
    """The bytes that aren't zero, in runs of at most 256 from a multiple of 256."""
    return [(i, data[i:i + 256].rstrip(b"\0")) for i in range(0, len(data), 256) if any(data[i:i + 256])]

def module(names):
    out = ["""from Prim.Native.Nat use ℕ, ◌*◌, ◌+◌, ◌/◌, ◌%◌
from Rattle.arm64_darwin.specs.MachO use File, MachO, parse
from native.Bool use eqb
from native.List use get_or
from std.Bool use cond
from std.List use List, [], ◌∷◌
from std.Option use Option

abbrev pick : List (ℕ × List ℕ) → ℕ → List ℕ
pick [] _ = []
pick ((at, bytes) ∷ rest) wanted = cond (eqb at wanted) bytes (pick rest wanted)
"""]
    for name, path in names:
        data = open(path, "rb").read()
        items = ",\n    ".join(f"({i // 256}, [ {', '.join(map(str, c))} ])" for i, c in chunks(data))
        out.append(f"""
{name} : Option MachO
{name} = parse (record {{ size = {len(data)}; byte = λ i. get_or (pick {name}_bytes (i / 256)) (i % 256) 0 }})
""".replace(f"\n{name} :", f"\nabbrev {name}_bytes : List (ℕ × List ℕ)\n{name}_bytes = [\n    {items} ]\n\nabbrev {name} :", 1))
    return "".join(out)

def expected(path):
    """From Apple's tools: segments, entry, stack and pointers."""
    segments, entry, stack, kind, now = [], None, 0, None, {}
    for line in run("otool", "-l", path).splitlines():
        words = line.split()
        if len(words) < 2: continue
        if words[0] == "cmd": kind = words[1]; section = False
        if words[0] == "sectname": section = True
        if kind == "LC_SEGMENT_64" and not section:
            now[words[0]] = words[1]
            if words[0] == "flags":
                n = lambda key: int(now[key], 0)
                segments.append([n("vmaddr"), n("vmsize"), n("fileoff"), n("filesize"), n("maxprot"), n("initprot"), n("nsects"), n("flags")])
        if kind == "LC_MAIN" and words[0] == "entryoff": entry = int(words[1])
        if kind == "LC_MAIN" and words[0] == "stacksize": stack = int(words[1])
    fixups = []
    for line in run("dyld_info", "-fixups", path).splitlines():
        words = line.split()
        if len(words) >= 5 and words[2].startswith("0x"):
            place = int(words[2], 16) - segments[1][0]
            if words[3] == "bind": fixups.append(("binds", place, words[4].split("/")[-1]))
            else: fixups.append(("rebases", place, int(words[4], 16) - segments[1][0]))
    return segments[1:], entry, stack, fixups

def found(text):
    numbers = lambda s: [int(n, 0) for n in re.findall(r"\b(?:0x[0-9a-fA-F]+|\d+)\b", s)]
    head, tail = text.split("fixups", 1)
    segments = [numbers(m) for m in re.findall(r"record\s*\{([^{}]*address[^{}]*)\}", head)]
    entry = int(re.search(r"entry = (\d+)", text)[1]); stack = int(re.search(r"stack = (\d+)", text)[1])
    fixups = []
    for m in re.finditer(r"binds (\d+)\s+\(([^)]*)\)\s+(\d+)|rebases (\d+)\s+(\d+)\s+(\d+)", text):
        if m[1]: fixups.append(("binds", int(m[1]), bytes(numbers(m[2])).decode()))
        else: fixups.append(("rebases", int(m[4]), int(m[5]) + (int(m[6]) << 56)))
    return segments, entry, stack, fixups

def main():
    bad = 0
    with tempfile.TemporaryDirectory() as at:
        lib = f"{at}/lib"; os.makedirs(f"{lib}/src/specs")
        mounts = {"Rattle.arm64_darwin": ".", "Arm64": model, **{n: f"{rattle}/rattle/logic/semantics/{p}" for n, p in
                  [("RattleIeee", "ieee"), ("RattleIntegers", "integers"), ("RattleLanguage", "language")]},
                  "std": f"{rattle}/antt/lib", "native": f"{rattle}/antt/lib/native"}
        json.dump({"name": "Compared", "mounts": mounts, "native-extensions": ["nat", "char", "string"]}, open(f"{lib}/antt-project.json", "w"))
        open(f"{lib}/src/Lib.antt", "w").write("pub mod specs\npub mod Files\n")
        open(f"{lib}/src/specs.antt", "w").write("pub mod MachO\n")
        open(f"{lib}/src/specs/MachO.antt", "w").write(open(f"{here}/../specs/MachO.antt").read())
        built = []
        for name, (source, code, flags) in programs.items(): built.append((name, build(at, name, source, flags), code))
        for name, (source, code, _) in refused.items(): built.append((name, build(at, name, source), code))
        open(f"{lib}/src/Files.antt", "w").write(module([b[:2] for b in built]))
        for name, path, code in built:
            got = subprocess.run([path], capture_output=True).returncode
            if got != code: print(f"{name}: exited {got}, not {code}"); bad += 1
            text = subprocess.run([antt, "nf", f"{lib}/src/Files.antt", name], capture_output=True, text=True)
            if text.returncode: print(f"{name}: antt nf failed\n{text.stdout}{text.stderr}"); bad += 1; continue
            if os.environ.get("SHOW"): print(text.stdout)
            if name in refused:
                ok = "none" in text.stdout and "some" not in text.stdout
                print(f"{name}: {'refused, as it should be' if ok else 'TAKEN'}: {refused[name][2]}"); bad += not ok; continue
            want = expected(path)
            try: have = found(text.stdout)
            except (ValueError, TypeError): have = text.stdout[:500]
            same = have == want
            print(f"{name}: {'same' if same else 'DIFFERENT'}: {len(want[0])} segments, {len(want[3])} pointers"); bad += not same
            if not same: print("  tools:", want, "\n  parse:", have)
    sys.exit(bad != 0)

if __name__ == "__main__": main()
