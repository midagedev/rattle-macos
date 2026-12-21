# SPDX-License-Identifier: Apache-2.0
"""Check ARM64 one-source operations against the encoder, clang and AnTT."""
import ctypes
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

import o3

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "M7-writes"))
from measure import section

encoder = here.parents[2] / "compiler/backend/arm64/encode/src"
project = json.loads((here / "antt-project.json").read_text())
project["mounts"] = {k: str((here / v).resolve()) for k, v in project["mounts"].items()}
cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", "src"]


def emit(root):
    lib = re.sub(r"^(?:#!.*|pub mod \w+;)$", "", (encoder/"lib.rt").read_text(), flags=re.M)
    (root/"data.rs").write_bytes((encoder/"data.rt").read_bytes())
    (root/"main.rs").write_text(lib + """
pub mod data;
fn main() {
    for size in [Size::W, Size::X] {
        use data::OneSource::*;
        for op in [Rbit, Clz, Rev] {
            for d in 0..31 {
                for n in 0..31 {
                    println!("{}", data::one_source(size, op, d, n));
                }
            }
        }
    }
}
""")
    subprocess.run(["rustc", "--edition=2021", "main.rs", "-o", "emit"], cwd=root, check=True)
    rows = iter(map(int, subprocess.check_output([root/"emit"]).split()))
    words = {}
    for width in (32, 64):
        for name, op in [("rbit", 0), ("clz", 4), ("rev", 3 if width == 64 else 2)]:
            for d in range(31):
                for n in range(31):
                    w = next(rows)
                    expected = 0x5AC00000 | ((width == 64) << 31) | (op << 10) | (n << 5) | d
                    if w != expected:
                        raise ValueError((width, name, d, n, w, expected))
                    words[width, name, d, n] = (op, w)
    if next(rows, None) is not None:
        raise ValueError("extra encoder output")
    print(f"Checked {len(words)} encodings")
    return words


def native(root, words, model):
    assembly = [".text", ".globl _probe", "_probe:"]
    code = bytearray()
    cases = []
    for (width, name, d, n), (op, w) in words.items():
        if d or n:
            continue
        reg = "w0" if width == 32 else "x0"
        assembly.extend([f"{name} {reg},{reg}", "ret"])
        code.extend(struct.pack("<II", w, 0xD65F03C0))
        cases.append((width, name))
        label = f"native-{name}-{width}"
        model += f"""
pub {label} : word {int(width == 64)} {op} 0 0 ≡ {w}
{label} = refl
"""
    (root/"probe.s").write_text("\n".join(assembly)+"\n")
    subprocess.run(["clang", "-arch", "arm64", "-c", "probe.s"], cwd=root, check=True)
    if section((root/"probe.o").read_bytes()) != code:
        raise ValueError("clang disagrees with encoder")
    subprocess.run(["clang", "-arch", "arm64", "-dynamiclib", "probe.o", "-o", "probe.dylib"],
                   cwd=root, check=True)
    lib = ctypes.CDLL(str(root/"probe.dylib"))
    base = ctypes.cast(lib.probe, ctypes.c_void_p).value
    fn = ctypes.CFUNCTYPE(ctypes.c_uint64, ctypes.c_uint64)
    count = 0
    for index, (width, name) in enumerate(cases):
        call = fn(base + 8*index)
        for x in [0, 2**64-1, 0x123456789ABCDEF0, 0xAAAAAAAA55555555, *(1 << i for i in range(64))]:
            low = x % (1 << width)
            bits = f"{low:0{width}b}"
            expected = {"clz": width-low.bit_length(), "rbit": int(bits[::-1], 2),
                        "rev": int.from_bytes(low.to_bytes(width//8, "little"), "big")}
            if call(x) != expected[name]:
                raise ValueError((width, name, x))
            count += 1
            if name == "rbit":
                clz = fn(base + 8*cases.index((width, "clz")))
                if clz(call(x)) != ((low & -low).bit_length()-1 if low else width):
                    raise ValueError(("ctz", width, x))
                count += 1
    print(f"Checked {count} native results")
    return model


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root/"antt-project.json").write_text(json.dumps(project))
    (root/"src").mkdir()
    (root/"src/Pop.antt").write_bytes((here/"src/Pop.antt").read_bytes())
    path = root/"src/Lib.antt"
    words = emit(root)
    model = native(root, words, (here/"src/Lib.antt").read_text())
    for width in (32, 64):
        a = words[width, "rbit", 9, 0][1]
        b = words[width, "clz", 9, 9][1]
        model += o3.pair(f"chain-{width}", width, a, b, 0)
    if os.environ.get("M6_NATIVE_OBJECT"):
        obj = Path(os.environ["M6_NATIVE_OBJECT"])
        model += o3.inspect(obj, bytes(section(obj.read_bytes())), words)
    path.write_text(model)
    subprocess.run(cmd, cwd=root, check=True)
    # Break the forwarding edge while all imported lemmas are available.
    bad = model.replace(f"{a} {b}", f"{a} {b ^ 32}")
    path.write_text(bad)
    p = subprocess.run(cmd, cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if p.returncode != 1 or "in `chain-64`" not in p.stdout:
        raise ValueError(("chain-64", p.stdout[-1500:]))
    print("Rejected chain-64")
    mutations = [
        ("reverse 256 size x ≡ swap_bytes", "reverse 2 size x ≡ swap_bytes", "rev"),
        ("native-rev-64 : word 1 3 0 0", "native-rev-64 : word 1 2 0 0", "native-rev-64"),
        ("op * 1024", "op * 2048", "fields"),
        ("reverse 2 w x) ≡ count_trailing_zeros", "reverse 2 w x) ≡ count_leading_zeros", "ctz"),
        ("native-rbit-32 : word 0 0 0 0", "native-rbit-32 : word 1 0 0 0", "native-rbit-32"),
        ("native-clz-64 : word 1 4 0 0", "native-clz-64 : word 1 4 0 1", "native-clz-64"),
    ]
    for old, new, name in mutations:
        if model.count(old) != 1:
            raise ValueError(old)
        model = model.replace(old, new)
    path.write_text(model)
    p = subprocess.run(cmd, cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for _, _, name in mutations:
        if p.returncode != 1 or f"in `{name}`" not in p.stdout:
            raise ValueError((name, p.stdout[:500]))
        print("Rejected", name)
