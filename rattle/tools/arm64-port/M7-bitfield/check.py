# SPDX-License-Identifier: Apache-2.0
"""Compare the native encoder source, Apple assembler and ARM64 execution."""
import ctypes
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "M7-writes"))
from measure import section

encoder = here.parents[2]/"compiler/backend/arm64/encode/src"
config = json.loads((here/"antt-project.json").read_text())
config["mounts"] = {k: str((here/v).resolve()) for k, v in config["mounts"].items()}
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    # Preserve the exact data module and the root definitions it imports.
    lib = re.sub(r"^(?:#!.*|pub mod \w+;)$", "", (encoder/"lib.rt").read_text(), flags=re.M)
    (root/"data.rs").write_bytes((encoder/"data.rt").read_bytes())
    (root/"main.rs").write_text(lib + """
pub mod data;
fn main() {
    for size in [Size::W, Size::X] {
        for op in [data::ubfx, data::sbfx] {
            for low in 0..size_bits(size) {
                for width in 1..=size_bits(size)-low {
                    println!("{}", op(size, 0, 0, low, width));
                }
            }
        }
    }
}
""")
    subprocess.run(["rustc", "--edition=2021", "main.rs", "-o", "encoder"], cwd=root, check=True)
    words = list(map(int, subprocess.check_output([root/"encoder"]).split()))
    cases = [(bits, signed, low, width)
             for bits in (32, 64) for signed in (False, True)
             for low in range(bits) for width in range(1, bits-low+1)]
    if len(words) != len(cases):
        raise ValueError("unexpected encoder output count")
    assembly = [".text", ".globl _probe", "_probe:"]
    model = (here/"src/Lib.antt").read_text()
    for i, (bits, signed, low, width) in enumerate(cases):
        op = "sbfx" if signed else "ubfx"
        reg = "x0" if bits == 64 else "w0"
        assembly.extend([f"{op} {reg},{reg},#{low},#{width}", "ret"])
        if (low, width) in ((0, 8), (bits-1, 1), (0, bits), (3, 11)):
            model += f"""
pub word-{i} : raw (prefix {str(bits == 64).lower()} {str(signed).lower()}) {low} {width} 0 0 ≡ {words[i]}
word-{i} = refl
"""
    (root/"probe.s").write_text("\n".join(assembly)+"\n")
    subprocess.run(["clang", "-arch", "arm64", "-c", "probe.s"], cwd=root, check=True)
    code = section((root/"probe.o").read_bytes())
    if code != b"".join(struct.pack("<II", word, 0xD65F03C0) for word in words):
        raise ValueError("encoder and Apple assembler disagree")
    subprocess.run(["clang", "-arch", "arm64", "-dynamiclib", "probe.o", "-o", "probe.dylib"],
                   cwd=root, check=True)
    library = ctypes.CDLL(str(root/"probe.dylib"))
    address = ctypes.cast(library.probe, ctypes.c_void_p).value
    function = ctypes.CFUNCTYPE(ctypes.c_uint64, ctypes.c_uint64)
    for i, (bits, signed, low, width) in enumerate(cases):
        call = function(address + 8*i)
        boundary = 1 << (low+width-1)
        for x in [0, 2**64-1, boundary-1, boundary, boundary+1, 0xABCDEF0187654321]:
            value = (x >> low) % (1 << width)
            if signed and value >= 1 << (width-1):
                value -= 1 << width
            if call(x) != value % (1 << bits):
                raise ValueError((bits, signed, low, width, x))
    print(f"Matched {len(words)} words and {6*len(words)} native extractions", flush=True)

    (root/"antt-project.json").write_text(json.dumps(config))
    src = root/"src"
    src.mkdir()
    path = src/"Lib.antt"
    path.write_text(model)
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", src]
    subprocess.run(cmd, check=True)
    for old, new, claim in [
        ("(low + width - 1) * 1024))", "(low + width) * 1024))", "fields"),
        ("0x93400000", "0x93000000", "decoded"),
        ("regs ins.4", "regs ins.5", "execute"),
        ("cond (ltb v (2 ^ (width - 1))) v", "cond (ltb v (2 ^ width)) v", "byte-sign"),
        ("prefix wide true", "prefix wide false", "signed-step"),
        ("2 ^ (bits wide) - 2 ^ width + v", "2 ^ 64 - 2 ^ width + v", "sign-extension"),
        ("let y = 2 ^ b - 2 ^ w + v", "let y = 2 ^ b - 2 ^ w + v + 1", "high-ones"),
    ]:
        if model.count(old) != 1:
            raise ValueError(old)
        path.write_text(model.replace(old, new))
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 1 or f"in `{claim}`" not in result.stdout + result.stderr:
            raise ValueError((result.stdout + result.stderr)[:600])
        print("Rejected", new, flush=True)
