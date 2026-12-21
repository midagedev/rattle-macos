# SPDX-License-Identifier: Apache-2.0
"""Check ARM64 register extensions and moves against the original abstract machine."""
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
names = "Rax Rcx Rdx Rbx Rbp Rsi Rdi R8 R9 R10 R11 R12 R13 R14 R15 Rsp".split()


def extract(text, start):
    match = re.search(r"^" + start + r".*?^}", text, re.M | re.S)
    if not match:
        raise ValueError(start)
    return match.group() + "\n"


def emitted(tmp):
    text = (asm / "encode.rt").read_text()
    if text.count("ZeroExtend(r, width) => extend(out, r, width, false),") != 1:
        raise ValueError("review ZeroExtend dispatch")
    if text.count("SignExtend(r, width) => extend(out, r, width, true),") != 1:
        raise ValueError("review SignExtend dispatch")
    lib = re.sub(r"^(?:#!.*|pub mod \w+;)$", "", (encoder / "lib.rt").read_text(), flags=re.M)
    rust = lib + "\npub mod data;\nuse Width::*;\n"
    for kind in ("Register", "Width"):
        rust += "#[derive(Clone, Copy)]\n" + extract(
            (asm / "instruction.rt").read_text(), "pub enum " + kind + " ")
    rust += re.search(r"^pub const TEMP: .*;", text, re.M).group() + "\n"
    for name in ("word", "number", "is_sp", "readable", "writable", "written", "bits_of", "extend"):
        rust += extract(text, r"(?:pub )?fn " + name + r"\(")
    if text.count("Mov(r, from) => mov(out, r, from),") != 1:
        raise ValueError("review Mov dispatch")
    mov = extract(text, r"fn mov\(")
    # Limit the Source type to the arm under test and keep that arm intact.
    arm = re.search(r"^        Reg\(other\) => \{.*?^        \}", mov, re.M | re.S)
    if not arm or not mov[:arm.start()].endswith("match from {\n"):
        raise ValueError("review register move")
    rust += "enum Source { Reg(Register) }\nuse Source::*;\n"
    rust += mov[:arm.end()] + "\n    }\n}\n"
    rust += "fn main() {\n"
    for name in names:
        rust += f"""
    for signed in [false, true] {{
        for w in [Bits8, Bits16, Bits32, Bits64] {{
            let mut out = Vec::new();
            extend(&mut out, Register::{name}, w, signed);
            assert_eq!(out.len() % 4, 0);
            for bytes in out.chunks_exact(4) {{
                print!("{{}} ", u32::from_le_bytes(bytes.try_into().unwrap()));
            }}
            println!();
        }}
    }}
"""
    registers = ",".join(f"Register::{name}" for name in names)
    rust += f"""
    for dst in [{registers}] {{
        for src in [{registers}] {{
            let mut out = Vec::new();
            mov(&mut out, dst, Reg(src));
            println!("{{}}", u32::from_le_bytes(out.try_into().unwrap()));
        }}
    }}
"""
    (tmp / "main.rs").write_text(rust + "}\n")
    (tmp / "data.rs").write_bytes((encoder / "data.rt").read_bytes())
    subprocess.run(["rustc", "--edition=2021", "main.rs", "-o", "emit"], cwd=tmp, check=True)
    return [list(map(int, row.split())) for row in subprocess.check_output([tmp / "emit"]).splitlines()]


for module in ("Machine", "Loaded", "Instructions", "Encoding"):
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
    if len(words) != 128 + 256:
        raise ValueError("unexpected emitter count")
    for i, sequence in enumerate(words[:128]):
        r, w = names[i//8], (8, 16, 32, 64)[i%4]
        signed = i % 8 >= 4
        op = "SignExtend" if signed else "ZeroExtend"
        if w == 64:
            if sequence:
                raise ValueError("expected identity")
            continue
        if r == "Rsp":
            # ADD X16,SP,#0 then bitfield on X16 then ADD SP,X16,#0.
            before, code, after = sequence
            model += f"""
pub copies-{i} : ({before} / 1024 ≡ 0x91000000 / 1024)
    × ({after} / 1024 ≡ 0x91000000 / 1024)
    × (move {before} ≡ copy 31 16) × (move {after} ≡ copy 16 31)
copies-{i} = (refl, refl, refl, refl)
"""
            n, run, source = "16", f"stack {before} {code} {after}", "(copy 31 16 regs)"
        else:
            code, = sequence
            n, run, source = f"(home {r})", f"step (decode {code})", "regs"
        unfold = "unfolding Rattle.assembler.specs.Loaded.sign_extend\n" if signed else ""
        model += f"""
pub encoding-{i} : {code} ≡ raw (prefix true {str(signed).lower()}) 0 {w} {n} {n}
encoding-{i} = refl

pub refines-{i} : Refines ({op} {r} Bits{w}) ({run})
{unfold}refines-{i} s regs agree r = grind (agree r, agree {r})
"""
        if signed:
            model += f"""
pub bounded-{i} : (regs : ℕ → ℕ) → ({run}) regs (home {r}) < 2 ^ 64
bounded-{i} regs = signed-range {w} {n} {source} omega omega omega
"""
    for i, (code,) in enumerate(words[128:]):
        dst, source = names[i//16], names[i%16]
        fields = "(refl, refl, refl)" if "Rsp" in (dst, source) else "(refl, refl, refl, refl)"
        model += f"""
pub mov-{i} : move-code {dst} {source} {code} × Refines (Mov {dst} (Reg {source})) (move-step {code})
mov-{i} = project-move {dst} {source} {code} {fields} refl
"""
    path = src / "Lib.antt"
    path.write_text(model)
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", src]
    subprocess.run(cmd, check=True)
    # One additional dependency check for several independent broken claims.
    mutations = [
        ("refines-0 : Refines (ZeroExtend Rax", "refines-0 : Refines (ZeroExtend Rcx", "refines-0"),
        ("refines-1 : Refines (ZeroExtend Rax Bits16", "refines-1 : Refines (ZeroExtend Rax Bits8", "refines-1"),
        (f"encoding-2 : {words[2][0]}", f"encoding-2 : {words[2][0]^0x40000000}", "encoding-2"),
        ("refines-4 : Refines (SignExtend", "refines-4 : Refines (ZeroExtend", "refines-4"),
        ("s.register r < 2 ^ 64", "s.register r ≤ 2 ^ 64", "identity"),
        (f"stack {words[120][0]} {words[120][1]} {words[120][2]})\nrefines-120",
         f"stack {words[120][0]} {words[120][1]} {words[120][2] ^ 32})\nrefines-120", "refines-120"),
    ]
    for i, flip in [(0, 32), (1, 65536), (15, 1024), (255, 1)]:
        # Change the emitted word consistently in the claim and proof.
        claim = re.search(rf"^pub mov-{i} : .*\nmov-{i} = .*", model, re.M).group()
        code, = words[128+i]
        mutations.append((claim, claim.replace(str(code), str(code ^ flip)), f"mov-{i}"))
    for old, new, _ in mutations:
        if model.count(old) != 1:
            raise ValueError(old)
        model = model.replace(old, new)
    path.write_text(model)
    result = subprocess.run(cmd, capture_output=True, text=True)
    for _, new, name in mutations:
        if result.returncode != 1 or f"in `{name}`" not in result.stdout + result.stderr:
            raise ValueError((name, (result.stdout + result.stderr)[:600]))
        print("Rejected mutation in", name, flush=True)
