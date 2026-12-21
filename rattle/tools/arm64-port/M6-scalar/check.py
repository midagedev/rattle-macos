# SPDX-License-Identifier: Apache-2.0
"""Check scalar arithmetic selection against baseline on actual linked ARM64 bodies."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "M6-native"))
from calls import runtime, section

OPS = {"add": ("x + y", 8), "sub": ("x - y", 4), "mul": ("x * y", 12),
       "div": ("x / y", 3), "chain": ("(x - y) * y", 8)}
NAMES = {op+str(bits): bits for bits in (32, 64) for op in OPS}
VALUES = {
    32: [0, 0x80000000, 1, 0x807fffff, 0x00800000, 0x3f800000, 0xc0200000,
         0x7f7fffff, 0x7f800000, 0xff800000, 0x7fc00123, 0xff800123],
    64: [0, 0x8000000000000000, 1, 0x800fffffffffffff, 0x0010000000000000,
         0x3ff0000000000000, 0xc004000000000000, 0x7fefffffffffffff,
         0x7ff0000000000000, 0xfff0000000000000, 0x7ff8000000000123, 0xfff0000000000123],
}


def source():
    defs, checks = [], []
    for name, bits in NAMES.items():
        expr, expected = OPS[name[:-2]]
        defs.append(f"#[inline(never)]\nfn {name}(x: f{bits}, y: f{bits}) -> f{bits} {{ {expr} }}")
        checks.append(f"    if {name}(6.0, 2.0) != {expected}.0 {{ return {len(checks)+1}; }}")
    return "\n".join(defs + ["fn main() -> u8 {", *checks, "    42", "}"])


def offsets(path):
    syms = subprocess.check_output(["nm", "-n", path], text=True)
    listing = subprocess.check_output(["otool", "-tvV", path], text=True)
    frames = set(re.findall(r"^([0-9a-fA-F]+)\s+stp\s+x29, x30,", listing, re.M))
    entries = {}
    for name in ["_main", *NAMES]:
        label = name if name == "_main" else "app::"+name
        matches = re.findall(r"^([0-9a-fA-F]+) [Tt] "+label+"$", syms, re.M)
        addr, = [a for a in matches if name == "_main" or a in frames]
        entries[name] = int(addr, 16)
    return {name: entries[name]-entries["_main"] for name in NAMES}


def probe(work, obj):
    targets = offsets(obj)
    src = work/"probe.c"
    lines = ['#include <stdint.h>', '#include <stdio.h>',
             'extern uint64_t probe(uint64_t, uint64_t, uintptr_t);',
             'extern char anchor[] __asm__("_main");', 'int probe_main(void) {']
    for bits, values in VALUES.items():
        lines.append(f"uint64_t v{bits}[] = {{" + ",".join(f"{x}ULL" for x in values)+"};")
    for name, bits in NAMES.items():
        count = len(VALUES[bits])
        lines.append(f"""for(int i=0;i<{count};i++) for(int j=0;j<{count};j++) {{
    uint64_t result = probe(v{bits}[i],v{bits}[j],(uintptr_t)anchor + ({targets[name]}));
    if (fwrite(&result,sizeof result,1,stdout)!=1) return 1;
}}""")
    src.write_text("\n".join(lines+["return 0;", "}"]))
    exe = obj.with_suffix(".probe")
    subprocess.run(["cc", "-arch", "arm64", "-Wl,-e,_probe_main", src, obj, HERE/"probe.S",
                    runtime/"shim.c", runtime/"threads.c", "-o", exe], check=True)
    if offsets(exe) != targets:
        raise ValueError("linker moved an entry")
    data = subprocess.check_output([exe], timeout=30)
    if len(data) != 8*sum(len(VALUES[w])**2 for w in NAMES.values()):
        raise ValueError("short output")
    return data


def negative(work, obj, reference):
    # Change FADD to FSUB in the emitted objects. Both argument matrices
    # must now match the corresponding subtraction, with no other changes.
    data = bytearray(obj.read_bytes())
    code = section(data)
    targets = offsets(obj)
    symbols = subprocess.check_output(["nm", "-n", obj], text=True)
    anchor, = re.findall(r"^([0-9a-fA-F]+) T _main$", symbols, re.M)
    expected = bytearray(reference)
    for bits, opcode in ((32, 0x1e212800), (64, 0x1e612800)):
        start = int(anchor, 16) + targets[f"add{bits}"]
        end = start + bytes(code[start:start+128]).index(bytes.fromhex("c0035fd6"))
        hits = [i for i in range(start, end, 4)
                if int.from_bytes(code[i:i+4], "little") == opcode]
        site, = hits
        code[site:site+4] = (opcode ^ 0x1000).to_bytes(4, "little")
        size = len(VALUES[bits])**2 * 8
        i = list(NAMES).index(f"add{bits}") * size
        j = list(NAMES).index(f"sub{bits}") * size
        if reference[i:i+size] == reference[j:j+size]:
            raise ValueError("addition and subtraction probes indistinguishable")
        expected[i:i+size] = reference[j:j+size]
    altered = work/"altered.o"
    altered.write_bytes(data)
    if probe(work, altered) != expected:
        raise ValueError("unexpected result after replacing both additions")
    print("Both opcode changes detected, all unaffected results identical")


def check(compiler, work, control):
    app = work/"main.rt"
    app.write_text(source())
    results = []
    for mode, flags in (("baseline", ["--baseline"]), ("native", ["-O3", "--whole-program"])):
        obj = work/(mode+".o")
        p = subprocess.run([compiler, "build", "--unproved", "--target", "aarch64-macos",
                            *flags, "--crate-name", "app", "--output", obj, f"app={app}"],
                           env={**os.environ, "RATTLE_NATIVE_TRACE": "1"},
                           text=True, stderr=subprocess.PIPE, timeout=90)
        if p.returncode:
            raise ValueError(p.stderr)
        selected = set(re.findall(r"^native-arm64 selected app::(\w+)$", p.stderr, re.M))
        expected = set() if mode == "baseline" or control else {n for n in NAMES if not n.startswith("chain")}
        if selected != expected:
            raise ValueError((selected, expected, p.stderr))
        exe = work/mode
        subprocess.run(["cc", "-arch", "arm64", obj, runtime/"shim.c", runtime/"threads.c", "-o", exe], check=True)
        if subprocess.run([exe], timeout=30).returncode != 42:
            raise ValueError(mode)
        results.append(probe(work, obj))
        print(mode, "selected", len(selected), "text bytes", len(section(obj.read_bytes())), flush=True)
    if results[0] != results[1]:
        raise ValueError("floating-point result bits differ")
    negative(work, work/"native.o", results[0])
    print(len(results[0])//8, "bit-identical results including signed zeros, subnormals, infinities and NaNs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--control", action="store_true", help="require no scalar selection in an older compiler")
    args = parser.parse_args()
    work = Path(tempfile.mkdtemp(prefix="m6-scalar."))
    print(work, flush=True)
    check(args.compiler.resolve(strict=True), work, args.control)
