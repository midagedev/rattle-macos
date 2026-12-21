# SPDX-License-Identifier: Apache-2.0
"""Exercise real cold leaves in a second link of the unchanged assembler object."""
import re
from pathlib import Path
import subprocess
import sys
import tempfile

import calls
import packing

leaves = {
    "core::num::bits::impl-u32::scatter": 32,
    "core::num::bits::impl-u64::scatter": 64,
    "core::num::bits::impl-u32-3::gather": 32,
}


def positions(path):
    names = subprocess.check_output(["nm", "-n", path], text=True)
    out = {}
    for name in [*leaves, "_main"]:
        entry, = re.findall(r"^([0-9a-fA-F]+) [Tt] " + re.escape(name) + "$", names, re.M)
        out[name] = int(entry, 16)
    return out


def probe(obj, work, native=True):
    pos = positions(obj)
    origin = pos["_main"]
    code = calls.section(obj.read_bytes())
    asm = subprocess.check_output(["otool", "-tvV", obj], text=True)
    rows = packing.rust_bytes(work)
    tests = []
    for name, bits in leaves.items():
        base = pos[name]
        if code[base:base+4] != bytes.fromhex("fd7bbfa9"):
            raise ValueError(f"not a frame entry {name}")
        if native:
            moves = "e003002a" if bits == 32 else ""
            body = bytes.fromhex(moves + "01000014 e60300aa bf030091 fd7bc1a8 c0035fd6")
            if code[base+28:base+28+len(body)] != body:
                raise ValueError(f"unexpected native sequence {name}")
        sites = re.findall(r'\bbl\s+"?' + re.escape(name) + r'(?:\.thunk)?"?$', asm, re.M)
        if not sites:
            raise ValueError(f"no direct calls to {name}")
        print(name, len(sites), "static call sites")
        for row in rows[(bits//32-1)::2]:
            number, little = re.fullmatch(r"(\d+) \[(.*?)\] \[.*\]", row).groups()
            word = int.from_bytes(bytes(map(int, little.split(", "))), "little")
            source, expected = int(number), word
            if name.endswith("gather"):
                # Padding in the argument register is not part of the array.
                source, expected = word | 0xdeadbeef00000000, int(number)
            cast = "(uint32_t)" if bits == 32 and name.endswith("scatter") else ""
            tests.append(f"if ({cast}probe({source}ULL, (uintptr_t)anchor + ({base-origin})) "
                         f"!= {expected}ULL) return {len(tests)+1};")
    source = work/"probe.c"
    source.write_text("""
#include <stdint.h>
extern uint64_t probe(uint64_t, uintptr_t);
extern char anchor[] __asm__("_main");
int probe_main(void) {
""" + "\n".join(tests) + "\nreturn 0;\n}\n")
    exe = work/"probe"
    subprocess.run(["cc", "-arch", "arm64", "-Wl,-e,_probe_main", source, obj,
                    Path(__file__).with_name("byte-calls.S"), calls.runtime/"shim.c",
                    calls.runtime/"threads.c", "-o", exe], check=True)
    linked = positions(exe)
    if any(linked[n]-linked["_main"] != pos[n]-origin for n in leaves):
        raise ValueError("linker rearranged probe targets")
    subprocess.run([exe], check=True, timeout=30)
    print(len(tests), "direct cold-leaf calls matched rustc")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        obj = Path(sys.argv[1])
        probe(obj, Path(tmp))
        probe(obj.with_name("baseline.o"), Path(tmp), native=False)
