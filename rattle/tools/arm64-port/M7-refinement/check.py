# SPDX-License-Identifier: Apache-2.0
"""Check ARM64 register extensions and moves against the original abstract machine."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import arithmetic
import carry
import constants
import logic
import selection
import products
import division

here = Path(__file__).resolve().parent
root = here.parents[2]
backend = root / "compiler/backend"
asm = backend / "arm64/assembler/src"
encoder = backend / "arm64/encode/src"
names = "Rax Rcx Rdx Rbx Rbp Rsi Rdi R8 R9 R10 R11 R12 R13 R14 R15 Rsp".split()


# Single low and high halfwords, dense pairs and sign boundaries.
values = [0, 1, 65535, 65536, 0x45670000, 0x12345678, 0x7FFF1234,
          -1, -2, -65536, -65537, -0x45670001, -0x12345679, -0x7FFF1235]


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
    # Only the memory arm requires the rest of the assembler.
    arm = re.search(r"^        Reg\(other\) => \{.*?^        \}", mov, re.M | re.S)
    if not arm or not mov[:arm.start()].endswith("match from {\n"):
        raise ValueError("review register move")
    immediate = re.search(r"^        Imm\(n\) => .*,$", mov, re.M)
    if not immediate:
        raise ValueError("review immediate move")
    rust += "pub mod imm; pub mod memory; use imm::MAX_MATERIALIZE;\n"
    for name in ("materialize", "extended", "set_constant"):
        rust += extract(text, r"(?:pub )?fn " + name + r"\(")
    rust += "enum Source { Reg(Register), Imm(i32) }\nuse Source::*;\n"
    rust += mov[:arm.end()] + "\n" + immediate.group() + "\n    }\n}\n"
    if text.count("MovAbs(r, n) => set_constant(out, r, n),") != 1:
        raise ValueError("review MovAbs dispatch")
    rust += carry.harness(text, (asm / "flags.rt").read_text(), extract, names)
    rust += arithmetic.harness(text, extract, names)
    rust += products.harness(text, extract, names)
    rust += division.harness(text, extract, names)
    rust += selection.harness(text, (asm / "instruction.rt").read_text(), extract, names)
    rust += logic.harness(text, (asm / "instruction.rt").read_text(), extract, names)
    rust += """
fn main() {
    if std::env::args().nth(1).as_deref() == Some("divisions") { return divisions(); }
    if std::env::args().nth(1).as_deref() == Some("products") { return products(); }
    if std::env::args().nth(1).as_deref() == Some("carry") { return chain_probes(); }
    if std::env::args().nth(1).as_deref() == Some("select") { return selections(); }
    if std::env::args().nth(1).as_deref() == Some("arith") { return arithmetic_probes(); }
    if std::env::args().nth(1).as_deref() == Some("registers") { return register_probes(); }
    if std::env::args().nth(1).as_deref() == Some("logic") { return probes(); }
    if std::env::args().nth(1).is_some() {
        for line in std::io::stdin().lines() {
            let mut out = Vec::new();
            let v = line.unwrap().parse().unwrap();
            let plan = imm::wide_moves(v, Size::X);
            for m in &plan.moves[..plan.count] {
                print!("{} ", data::move_wide(Size::X, m.op, 0, m.hw, m.imm16));
            }
            let field = imm::bitmask(v, Size::X).unwrap_or(u32::MAX);
            if field != u32::MAX {
                assert_eq!(imm::bitmask_value(field, Size::X), Some(v));
                for rd in 0..31 {
                    let word = data::logic_imm(Size::X, data::Logic::Orr, rd, ZR, field);
                    assert_eq!(word, 0xB20003E0 + (field << 10) + rd);
                }
            }
            print!("|{}|", field);
            set_constant(&mut out, Register::Rdi, v);
            assert_eq!(out.len() % 4, 0);
            for bytes in out.chunks_exact(4) {
                print!("{} ", u32::from_le_bytes(bytes.try_into().unwrap()));
            }
            println!();
        }
        return;
    }
"""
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
    rust += f"""
    for dst in [{registers}] {{
        for n in {values} {{
            let mut out = Vec::new();
            mov(&mut out, dst, Imm(n));
            assert_eq!(out.len() % 4, 0);
            for bytes in out.chunks_exact(4) {{
                print!("{{}} ", u32::from_le_bytes(bytes.try_into().unwrap()));
            }}
            println!();
        }}
    }}
"""
    (tmp / "main.rs").write_text(rust + "}\n")
    for module in ("data", "imm", "memory"):
        (tmp / f"{module}.rs").write_bytes((encoder / f"{module}.rt").read_bytes())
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
    (src / "Sdiv.antt").write_bytes((here / "src/Sdiv.antt").read_bytes())
    model = (here / "src/Lib.antt").read_text()
    words = emitted(tmp)
    if len(words) != 128 + 256 + len(values)*16:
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
    for i, (code,) in enumerate(words[128:384]):
        dst, source = names[i//16], names[i%16]
        fields = "(refl, refl, refl)" if "Rsp" in (dst, source) else "(refl, refl, refl, refl)"
        model += f"""
pub mov-{i} : move-code {dst} {source} {code} × Refines (Mov {dst} (Reg {source})) (move-step {code})
mov-{i} = project-move {dst} {source} {code} {fields} refl
"""
    for i, sequence in enumerate(words[384:]):
        r = names[i//len(values)]
        value = values[i % len(values)]
        n = value if value >= 0 else -1-value
        dest = "16" if r == "Rsp" else f"(home {r})"
        sign = "z" if value >= 0 else "n"
        literal = f"pos {n}" if value >= 0 else f"negsuc {n}"
        prefix = 0xD2800000 if value >= 0 else 0x92800000
        if r == "Rsp":
            *sequence, after = sequence
            if after != 0x9100021F:
                raise ValueError("unexpected SP copy")
        if n < 65536 or n % 65536 == 0:
            first, = sequence
            high = n >= 65536
            arg = n//65536 if high else n
            base = prefix + (0x200000 if high else 0)
            shape = "high" if high else "single"
            run = f"initial {first}"
            expected = f"{first} ≡ {base} + {arg} * 32 + {dest}"
            check = "refl"
        else:
            first, last = sequence
            shape, arg = "pair", n
            run = f"λ (regs : ℕ → ℕ). keep-one {last} (initial {first} regs)"
            hi = n//65536 if value >= 0 else 65535 - n//65536
            expected = (f"({first} ≡ {prefix} + {n % 65536} * 32 + {dest})"
                        f" × ({last} ≡ 0xF2A00000 + {hi} * 32 + {dest})")
            check = "(refl, refl)"
        proof = f"{shape}-{sign} {r} {arg} omega omega"
        if r == "Rsp":
            run = f"λ regs. move {after} (({run}) regs)"
            proof = "λ s regs agree j. grind (agree j)"
        model += f"""
pub wide-{i} : {expected}
wide-{i} = {check}

pub imm-{i} : Refines (Mov {r} (Imm ({literal}))) ({run})
imm-{i} = {proof}
"""
    model = constants.run(tmp, model)
    model = logic.run(tmp, model)
    model = logic.registers(tmp, model, names)
    seeds = {}
    model = arithmetic.run(tmp, model, names, seeds)
    model = selection.run(tmp, model, names)
    model = products.run(tmp, model, names)
    model = division.run(tmp, model, names)
    model = carry.run(tmp, model, names, seeds)
    path = src / "Lib.antt"
    path.write_text(model)
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", src]
    subprocess.run(cmd, check=True)
    # One additional dependency check for several independent broken claims.
    mutations = [
        ("normalized true false c ≡ not c", "normalized true false c ≡ c", "carry-transition"),

        ("test Below (compared x y) ≡ not carry", "test Below (compared x y) ≡ carry", "cmp-nzcv"),

        ("0xEA00001F + d * 65536", "0xEA00001E + d * 65536", "test-result"),

        ("(cond (repeats 2 v) 2 4)", "(cond (repeats 2 v) 4 2)", "found-period"),
        ("count_low_ones e x + count_trailing_zeros e x ≤ e",
         "count_low_ones e x + count_trailing_zeros e x < e", "population"),

        ("field = 4096 + rot * 64 + (count - 1) in\n    let w = physical field (home r) in\n    Refines",
         "field = 4096 + rot * 32 + (count - 1) in\n    let w = physical field (home r) in\n    Refines", "sound-64"),

        ("ltb (hits v 0) (hits v 65535)", "ltb (hits v 65535) (hits v 0)", "size-choice"),

        ("0xB24003E0 + rotation * 65536", "0xB24003E0 + rotation * 32768", "logical-64"),
        ("(65535 - x) * 2 ^ (16 * lane)", "(65534 - x) * 2 ^ (16 * lane)", "seed-n"),
        ("patch c 3 (v / 2 ^ 48 % 65536)))", "patch c 3 (v / 2 ^ 32 % 65536)))", "movabs-overlay"),

        ("refines-0 : Refines (ZeroExtend Rax", "refines-0 : Refines (ZeroExtend Rcx", "refines-0"),
        ("refines-1 : Refines (ZeroExtend Rax Bits16", "refines-1 : Refines (ZeroExtend Rax Bits8", "refines-1"),
        (f"encoding-2 : {words[2][0]}", f"encoding-2 : {words[2][0]^0x40000000}", "encoding-2"),
        ("refines-4 : Refines (SignExtend", "refines-4 : Refines (ZeroExtend", "refines-4"),
        ("s.register r < 2 ^ 64", "s.register r ≤ 2 ^ 64", "identity"),
        (f"stack {words[120][0]} {words[120][1]} {words[120][2]})\nrefines-120",
         f"stack {words[120][0]} {words[120][1]} {words[120][2] ^ 32})\nrefines-120", "refines-120"),
    ]
    for i, flip in [(5, 32), (8, 1 << 30), (12, 1 << 21)]:
        code = words[384+i][-1]
        label = "wide" if i == 12 else "imm"
        claim = re.search(rf"^pub {label}-{i} : .*", model, re.M).group()
        mutations.append((claim, claim.replace(str(code), str(code ^ flip)), f"{label}-{i}"))
    for i, flip in [(0, 32), (1, 65536), (15, 1024), (255, 1)]:
        # Change the emitted word consistently in the claim and proof.
        claim = re.search(rf"^pub mov-{i} : .*\nmov-{i} = .*", model, re.M).group()
        code, = words[128+i]
        mutations.append((claim, claim.replace(str(code), str(code ^ flip)), f"mov-{i}"))
    claim = re.search(r"^pub recognized-2-true : logical (\d+) .*", model, re.M)
    mutations.append((claim.group(), claim.group().replace(claim[1], str(int(claim[1]) ^ 65536)),
                      "recognized-2-true"))
    for name, flip in [("alu-or-0", 1 << 30), ("alu-xor-1", 32)]:
        claim = re.search(rf"^pub {name} : .*alu-step (\d+).*\n{name} = .*", model, re.M)
        mutations.append((claim.group(), claim.group().replace(claim[1], str(int(claim[1]) ^ flip)), name))
    for label, flip in [("reg-and-rax-rax", 65536), ("reg-xor-rsp-rdi", 32)]:
        claim = re.search(rf"^pub {label} : .*?reg-step (\d+).*", model, re.M)
        mutations.append((claim.group(), claim.group().replace(claim[1], str(int(claim[1]) ^ flip)), label))
    for label, flip in [("arith-add-rax-rax", 1 << 29), ("arith-cmp-rdi-rsi", 1)]:
        claim = re.search(rf"^pub {label} : .*?\) (\d+) .*\n{label} = .*", model, re.M)
        mutations.append((claim.group(), claim.group().replace(claim[1], str(int(claim[1]) ^ flip)), label))
    for label, flip in [("chain-adc-rax-rax", 1 << 30), ("chain-sbb-rdi-rsi", 65536)]:
        claim = re.search(rf"^pub {label} : .*?\) (\d+) .*\n{label} = .*", model, re.M)
        mutations.append((claim.group(), claim.group().replace(claim[1], str(int(claim[1]) ^ flip)), label))
    for label in ("arith-sub-rsi-rdi", "chain-sbb-rsi-rax"):
        claim = re.search(rf"^pub {label} : .* false$", model, re.M).group()
        mutations.append((claim, claim.replace(" false", " true"), label))
    for label, marker, flip in [("cmov-10-1", "choose", 32),
                                ("set-3", "set-byte", 4096), ("set-0", "set-byte", 1)]:
        claim = re.search(rf"^pub {label} : .*?{marker} (\d+).*\n{label} = .*", model, re.M)
        mutations.append((claim.group(), claim.group().replace(claim[1], str(int(claim[1]) ^ flip)), label))
    for label, idx, flip in [("mul-rax", 0, 65536), ("mul-rdx", 1, 1), ("mul-rdi", 2, 1), ("imul-rsi", 0, 32)]:
        claim = re.search(rf"^pub {label} : .*", model, re.M).group()
        word = re.findall(r"[0-9]{9,}", claim)[idx]
        mutations.append((claim, claim.replace(word, str(int(word) ^ flip)), label))
    for label, idx, flip in [("div-rax", 0, 65536), ("div-rsi", 1, 1024), ("div-rdi", 2, 1),
                             ("idiv-rdx", 0, 65536), ("idiv-rax", 1, 1024), ("idiv-rsi", 2, 1)]:
        claim = re.search(rf"^pub {label} : .*?(?:quotient-step|signed-step-div) .*", model, re.M | re.S).group().split(" regs)")[0]
        word = re.findall(r"[0-9]{9,}", claim)[idx]
        mutations.append((claim, claim.replace(word, str(int(word) ^ flip)), label))
    for label, flip in [("cqo-word", 1 << 30), ("cqo-step", 32)]:
        claim = re.search(rf"^pub {label} : .*?[0-9]{{9,}}", model, re.M | re.S).group()
        word = re.findall(r"[0-9]{9,}", claim)[0]
        mutations.append((claim, claim.replace(word, str(int(word) ^ flip)), label))
    first = re.search(r"^pub plan-0 : .*", model, re.M).group()
    mutations.append((first, first.replace("≡ false", "≡ true"), "plan-0"))
    for old, new, _ in mutations:
        if model.count(old) != 1:
            raise ValueError(old)
        model = model.replace(old, new)
    # Positive coverage is exhaustive. In the rejection pass the thousands
    # of unaffected, independent register fixtures add no negative coverage.
    targets = {name for _, _, name in mutations}
    model = re.sub(r"^pub ((?:reg|arith|chain)-(?:adc|sbb|add|sub|cmp|and|or|xor)-r[0-9a-z]+-r[0-9a-z]+) : .*?\n\n",
                   lambda m: m.group() if m[1] in targets else "", model, flags=re.M | re.S)
    path.write_text(model)
    result = subprocess.run(cmd, capture_output=True, text=True)
    for _, new, name in mutations:
        if result.returncode != 1 or f"in `{name}`" not in result.stdout + result.stderr:
            raise ValueError((name, (result.stdout + result.stderr)[:600]))
        print("Rejected mutation in", name, flush=True)
