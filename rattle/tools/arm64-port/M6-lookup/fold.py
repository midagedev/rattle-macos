# SPDX-License-Identifier: Apache-2.0
"""Exercise the late field selector and its rejection path on Apple Silicon."""
import ctypes
from pathlib import Path
import re
import subprocess
import tempfile

here = Path(__file__).resolve().parent
encoder = here.parents[2]/"compiler/backend/arm64/encode/src"


def test(root):
    lib = re.sub(r"^(?:#!.*|pub mod \w+;)$", "", (encoder/"lib.rt").read_text(), flags=re.M)
    for name in ("data", "branch"):
        (root/(name+".rs")).write_bytes((encoder/(name+".rt")).read_bytes())
    (root/"lib.rs").write_text(lib+"\npub mod data;\npub mod branch;\n")
    subprocess.run(["rustc", "--edition=2021", "--crate-name", "arm64_encode", "--crate-type", "rlib",
                    "lib.rs"], cwd=root, check=True)
    (root/"fields.rs").write_bytes((here.parent/"M6-native/fields.rt").read_bytes())
    (root/"main.rs").write_text("""
mod fields;
fn main() {
    for row in std::io::stdin().lines() {
        let words: Vec<u32> = row.unwrap().split_whitespace().map(|s| s.parse().unwrap()).collect();
        for w in fields::fold(&words).unwrap_or_default() { print!("{w} "); }
        println!();
    }
}
""")
    subprocess.run(["rustc", "--edition=2021", "--extern", "arm64_encode=libarm64_encode.rlib",
                    "main.rs"], cwd=root, check=True)
    cases, lines = [], []
    for reg in (0, 1):
        for mask in (15, 31):
            for const in (0, 0xBA000400, 0x6F410400, 0x4E080400, 0xffffffff, 0x5555aaaa):
                low = (0x12000c08 if mask == 15 else 0x12001008) | ((1-reg) << 5)
                words = [0x2a0003e0, 0x2a0103e1, 0x12001002 | reg << 5, 0xaa0203e3,
                         0x531b6864, 0xaa0403e5, 0xd2800010 | (const & 65535) << 5,
                         0xf2a00010 | (const >> 16) << 5, 0x2a050206, 0xaa0603e7, low,
                         0xaa0803e9, 0x2a0900ea, 0xaa0a03eb, 0xaa0b03e0, 0xd65f03c0]
                cases.append((reg, mask, const, words))
                lines.append(words)
    rejected = [lines[0][:-1], lines[0]+[0]]
    for i in range(16):
        for bit in range(32):
            if (i in (6, 7) and 5 <= bit < 21):
                continue
            row = lines[0].copy()
            row[i] ^= 1 << bit
            rejected.append(row)
    data = "".join(" ".join(map(str, line))+"\n" for line in lines+rejected)
    outputs = subprocess.check_output([root/"main"], input=data, text=True).splitlines()
    if len(outputs) != len(lines)+len(rejected) or any(outputs[len(lines):]):
        raise ValueError("unexpected field match")
    asm = [".text"]
    for i, (_, _, _, old) in enumerate(cases):
        new = list(map(int, outputs[i].split()))
        if new != [old[10], 0x331b1008 | ((old[2] >> 5 & 1) << 5), old[6], old[7], 0x2a080200, 0xd65f03c0]:
            raise ValueError(new)
        for kind, body in (("old", old), ("new", new)):
            asm += [f".globl _{kind}{i}", f"_{kind}{i}:", ".long "+", ".join(map(hex, body))]
    (root/"probe.s").write_text("\n".join(asm)+"\n")
    subprocess.run(["clang", "-arch", "arm64", "-dynamiclib", "probe.s", "-o", "test.dylib"],
                   cwd=root, check=True)
    lib = ctypes.CDLL(str(root/"test.dylib"))
    count = 0
    for i, (reg, mask, const, _) in enumerate(cases):
        for kind in ("old", "new"):
            fn = getattr(lib, kind+str(i))
            fn.argtypes = [ctypes.c_uint32]*2
            fn.restype = ctypes.c_uint32
            for x in range(32):
                for y in range(32):
                    pair = (x | 0xffffffc0, y | 0xaaaaaaa0)
                    expected = const | (pair[1-reg] & mask) | ((pair[reg] & 31) << 5)
                    if fn(*pair) != expected:
                        raise ValueError((i, x, y, kind))
                    count += 1
    print(len(cases), "pairs,", count, "calls,", len(rejected), "rejected mutations")
    return [(*case, list(map(int, line.split()))) for case, line in zip(cases, outputs)]


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        test(Path(folder))
