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
        use data::TwoSource::*;
        for op in [Lslv, Lsrv, Asrv, Rorv] {
            println!("{}", data::two_source(size, op, 0, 0, 1));
        }
    }
}
""")
    subprocess.run(["rustc", "--edition=2021", "main.rs", "-o", "encoder"], cwd=root, check=True)
    words = list(map(int, subprocess.check_output([root/"encoder"]).split()))
    cases = [(bits, op) for bits in (32, 64) for op in ("lslv", "lsrv", "asrv", "rorv")]
    if len(words) != len(cases):
        raise ValueError("unexpected encoder output count")
    assembly = [".text", ".globl _probe", "_probe:"]
    model = (here/"src/Lib.antt").read_text()
    for i, (bits, op) in enumerate(cases):
        r = "x" if bits == 64 else "w"
        assembly.extend([f"{op} {r}0,{r}0,{r}1", "ret"])
        model += f"""
pub native-{i} : word {str(bits == 64).lower()} {8+i%4} 1 0 0 ≡ {words[i]}
native-{i} = refl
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
    function = ctypes.CFUNCTYPE(ctypes.c_uint64, ctypes.c_uint64, ctypes.c_uint64)
    ones = 2**64-1
    checks = 0
    for i, (bits, op) in enumerate(cases):
        call = function(address + 8*i)
        sign = 1 << (bits-1)
        modulus = 1 << bits
        for raw in (0, 1, sign-1, sign, ones, 0xAAAAAAAA55555555, 0x12345678ABCDEF00):
            v = raw % modulus
            signed = v if v < sign else v-modulus
            for x in (*range(2*bits), ones, 2**63+5, 2**32+1):
                k = x % bits
                result = {"lslv": v << k, "lsrv": v >> k, "asrv": signed >> k,
                          "rorv": (v >> k) | (v << (bits-k))}[op] % modulus
                if call(raw, x) != result:
                    raise ValueError((bits, op, raw, x))
                checks += 1
                if raw == 0xAAAAAAAA55555555 and x in (0, bits-1, 2**63+5):
                    model += f"""
pub sample-{checks} : shift {bits} {8+i%4} {v} {k} ≡ {result}
sample-{checks} = refl
"""
    print(f"Matched {len(words)} words and {checks} native shifts", flush=True)
    extra = []
    if "M6_O3_OBJECT" in os.environ:
        from leaves import claims
        proofs, extra = claims(Path(os.environ["M6_O3_OBJECT"]).resolve())
        model += proofs
        print("Checking 16 register shifts, 48 immediate shifts and four source return values", flush=True)
    (root/"antt-project.json").write_text(json.dumps(config))
    src = root/"src"
    src.mkdir()
    path = src/"Lib.antt"
    path.write_text(model)
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", src]
    subprocess.run(cmd, check=True)
    for old, new, claim in [
        ("m * 65536", "m * 32768", "fields"),
        ("op * 1024", "op * 2048", "fields"),
        ("(bits wide - 1)", "(bits wide - 2)", "masked"),
        ("regs ins.2", "regs ins.3", "execute"),
        ("0 (2 ^ b - 2 ^ (b - k))", "0 (2 ^ b - 2 ^ (b - k) + 1)", "negative"),
    ] + extra:
        if model.count(old) != 1:
            raise ValueError(old)
        path.write_text(model.replace(old, new))
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 1 or f"in `{claim}`" not in result.stdout + result.stderr:
            raise ValueError((result.stdout + result.stderr)[:600])
        print("Rejected", new, flush=True)
