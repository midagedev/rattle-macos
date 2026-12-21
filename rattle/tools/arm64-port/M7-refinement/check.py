# SPDX-License-Identifier: Apache-2.0
"""Check ARM64 ZeroExtend against the original abstract machine."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

here = Path(__file__).resolve().parent
root = here.parents[2]
backend = root / "compiler/backend"
asm = backend / "arm64/assembler/src"
encoder = backend / "arm64/encode/src"
names = "Rax Rcx Rdx Rbx Rbp Rsi Rdi R8 R9 R10 R11 R12 R13 R14 R15".split()


def extract(text, start):
    match = re.search(r"^" + start + r".*?^}", text, re.M | re.S)
    if not match:
        raise ValueError(start)
    return match.group() + "\n"


def emitted(tmp):
    text = (asm / "encode.rt").read_text()
    if text.count("ZeroExtend(r, width) => extend(out, r, width, false),") != 1:
        raise ValueError("review ZeroExtend dispatch")
    lib = re.sub(r"^(?:#!.*|pub mod \w+;)$", "", (encoder / "lib.rt").read_text(), flags=re.M)
    rust = lib + "\npub mod data;\nuse Width::*;\n"
    for kind in ("Register", "Width"):
        rust += "#[derive(Clone, Copy)]\n" + extract(
            (asm / "instruction.rt").read_text(), "pub enum " + kind + " ")
    rust += re.search(r"^pub const TEMP: .*;", text, re.M).group() + "\n"
    for name in ("word", "number", "is_sp", "readable", "writable", "written", "bits_of", "extend"):
        rust += extract(text, r"(?:pub )?fn " + name + r"\(")
    rust += "fn main() {\n"
    for name in names:
        rust += f"""
    for w in [Bits8, Bits16, Bits32] {{
        let mut out = Vec::new();
        extend(&mut out, Register::{name}, w, false);
        println!("{{}}", u32::from_le_bytes(out.try_into().unwrap()));
    }}
"""
    (tmp / "main.rs").write_text(rust + "}\n")
    (tmp / "data.rs").write_bytes((encoder / "data.rt").read_bytes())
    subprocess.run(["rustc", "--edition=2021", "main.rs", "-o", "emit"], cwd=tmp, check=True)
    return list(map(int, subprocess.check_output([tmp / "emit"]).split()))


for module in ("Machine", "Instructions", "Encoding"):
    rel = f"specs/{module}.antt"
    if ((root / "build/mounts/assembler/src" / rel).read_bytes()
            != (backend / "x86/assembler" / rel).read_bytes()):
        raise ValueError(f"stale bootstrap mount for {module}")

with tempfile.TemporaryDirectory() as directory:
    tmp = Path(directory)
    config = json.loads((here / "antt-project.json").read_text())
    config["mounts"] = {k: str((here/v).resolve()) for k, v in config["mounts"].items()}
    (tmp / "antt-project.json").write_text(json.dumps(config))
    src = tmp / "src"
    src.mkdir()
    model = (here / "src/Lib.antt").read_text()
    words = emitted(tmp)
    if len(words) != 45:
        raise ValueError("unexpected emitter count")
    for i, code in enumerate(words):
        r, w = names[i//3], (8, 16, 32)[i%3]
        model += f"""
pub encoding-{i} : {code} ≡ raw (prefix true false) 0 {w} (home {r}) (home {r})
encoding-{i} = refl

pub refines-{i} : Refines {r} Bits{w} {code}
refines-{i} s regs agree r = grind (agree r, agree {r})
"""
    path = src / "Lib.antt"
    path.write_text(model)
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", src]
    subprocess.run(cmd, check=True)
    for old, new, name in [
        ("home Rcx = 3", "home Rcx = 6", "refines-0"),
        ("refines-1 : Refines Rax Bits16", "refines-1 : Refines Rax Bits8", "refines-1"),
        (f"encoding-2 : {words[2]}", f"encoding-2 : {words[2]^0x40000000}", "encoding-2"),
    ]:
        if model.count(old) != 1:
            raise ValueError(old)
        path.write_text(model.replace(old, new))
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 1 or f"in `{name}`" not in result.stdout + result.stderr:
            raise ValueError((result.stdout + result.stderr)[:600])
        print("Rejected", new, flush=True)
