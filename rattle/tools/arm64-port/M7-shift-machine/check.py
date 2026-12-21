# SPDX-License-Identifier: Apache-2.0
"""Check register shifts and flag bookkeeping against the actual assembler."""
import ctypes
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

here = Path(__file__).resolve().parent
base = here.parents[2]
asm = base / "compiler/backend/arm64/assembler/src"
encoder = base / "compiler/backend/arm64/encode/src"
names = "Rax Rcx Rdx Rbx Rbp Rsi Rdi R8 R9 R10 R11 R12 R13 R14 R15 Rsp".split()
homes = [6, 3, 2, 19, 29, 1, 0, 4, 5, 7, 8, 20, 21, 28, 27, 16]
ops = ["Shl", "Shr", "Sar"]
values = (0, 1, 2**63-1, 2**63, 2**64-1, 0xBADC0FFEE1234567)


def extract(text, item):
    return re.search("^" + item + r".*?^}", text, re.S | re.M).group() + "\n"


def compile_emitter(root):
    source = (asm/"encode.rt").read_text()
    inst = (asm/"instruction.rt").read_text()
    if source.count("Shift(op, r) => shift(out, flags, op, r),") != 1:
        raise ValueError("review Shift dispatch")
    for arm in ("ShiftImm(op, r, count) => shift_by(out, flags, op, r, count),",
                "Rorx(r, count) => rorx(out, r, count),"):
        if source.count(arm) != 1:
            raise ValueError(arm)
    lib = re.sub(r"^(?:#!.*|pub mod \w+;)$", "", (encoder/"lib.rt").read_text(), flags=re.M)
    (root/"data.rs").write_bytes((encoder/"data.rt").read_bytes())
    rust = lib + "\npub mod data;\nuse data::TwoSource;\n"
    for item in ["Register", "ShiftOp"]:
        rust += "#[derive(Clone, Copy)]\n" + extract(inst, "pub enum " + item + " ")
    rust += extract((asm/"flags.rt").read_text(), "pub enum Flags ")
    rust += re.search(r"^pub const TEMP: .*;", source, re.M).group()+"\n"
    for name in ("word", "number", "is_sp", "readable", "writable", "written", "shift", "shift_by", "rorx"):
        rust += extract(source, r"(?:pub )?fn " + name + r"\(")
    rust += f"""
fn main() {{
    for r in [{','.join('Register::'+r for r in names)}] {{
        for op in [ShiftOp::Shl, ShiftOp::Shr, ShiftOp::Sar] {{
            let mut flags = Flags::SubLike;
            let mut out = Vec::new();
            shift(&mut out, &mut flags, op, r);
            assert!(matches!(flags, Flags::Unknown));
            assert_eq!(out.len()%4, 0);
            for w in out.chunks_exact(4) {{
                print!("{{}} ", u32::from_le_bytes(w.try_into().unwrap()));
            }}
            println!();
        }}
        for n in 0..=255 {{
            for op in [Some(ShiftOp::Shl), Some(ShiftOp::Shr), Some(ShiftOp::Sar), None] {{
                let mut out = Vec::new();
                let mut flags = Flags::AddLike;
                if let Some(k) = op {{
                    shift_by(&mut out, &mut flags, k, r, n);
                    assert!(matches!(flags, Flags::Unknown));
                }} else {{
                    rorx(&mut out, r, n);
                    assert!(matches!(flags, Flags::AddLike));
                }}
                assert_eq!(out.len()%4, 0);
                for w in out.chunks_exact(4) {{
                    print!("{{}} ", u32::from_le_bytes(w.try_into().unwrap()));
                }}
                println!();
            }}
        }}
    }}
}}
"""
    (root/"main.rs").write_text(rust)
    subprocess.run(["rustc", "--edition=2021", "main.rs", "-o", "emit"], cwd=root, check=True)
    return iter(subprocess.check_output([root/"emit"], text=True).splitlines())


def probes(rows, model):
    cases = []
    for r, d in zip(names, homes):
        for i, op in enumerate(ops):
            code = list(map(int, next(rows).split()))
            w = 0x9AC32000 + i*1024 + d*33
            expected = [0x910003F0, w, 0x9100021F] if r == "Rsp" else [w]
            if code != expected:
                raise ValueError((r, op, code, expected))
            if r == "Rsp":
                continue
            theorem = ["left", "logical", "signed"][i]
            label = f"{op.lower()}-{r.lower()}"
            model += f"""
pub {label} : Correct (Shift {op} {r}) {r} {w}
{label} = {theorem} {r} omega
"""
            if r in ("Rdi", "Rcx"):
                cases.append((op, d, w, None))
        for n in range(256):
            k = n % 64
            for i, op in enumerate([*ops, "Rorx"]):
                code = list(map(int, next(rows).split()))
                prefix = [0xD3400000, 0xD3400000, 0x93400000, 0x93C00000][i]
                high = [(-k) % 64, k, k, d][i]
                low = [63-k, 63, 63, k][i]
                w = prefix + high*65536 + low*1024 + d*33
                expected = [0x910003F0, w, 0x9100021F] if r == "Rsp" else [w]
                if code != expected:
                    raise ValueError((r, op, n, code, expected))
                if r != "Rdi":
                    continue
                cases.append((op, d, w, n))
                if n not in (0, 1, 31, 63, 64, 127, 128, 255):
                    continue
                label = f"imm-{op.lower()}-{n}"
                if op == "Rorx":
                    claim = f"Keeps {r} {n} {w}"
                    proof = "preserve"
                else:
                    claim = f"Immediate (ShiftImm {op} {r} {n}) {r} {8+i} {w}"
                    proof = ["imm-left", "imm-right", "imm-signed"][i]
                model += f"""
pub {label} : {claim}
{label} = {proof} {r} {n} omega
"""
    if next(rows, None) is not None:
        raise ValueError("extra shift rows")
    print("Matched 48 variable and 16384 immediate sequences", flush=True)
    return cases, model


def run(root, cases):
    lines = [".text", ".globl _shifts", "_shifts:"]
    for op, d, w, _ in cases:
        lines.extend(["mov x3,x1", "msr nzcv,x2", f".long {w}", "mrs x4,nzcv",
                      "str x4,[x5]", f"mov x0,x{d}", "ret", ".balign 32"])
    rotations = [(n, w) for op, _, w, n in cases if op == "Rorx"]
    lines.extend([".globl _via_carry", "_via_carry:"])
    for _, w in rotations:
        lines.extend(["adds x0,x0,x1", f".long {w}", "adc x0,x0,xzr", "ret"])
    (root/"probe.s").write_text("\n".join(lines)+"\n")
    subprocess.run(["clang", "-arch", "arm64", "-dynamiclib", "probe.s", "-o", "probe.dylib"],
                   cwd=root, check=True)
    lib = ctypes.CDLL(str(root/"probe.dylib"))
    base_addr = ctypes.cast(lib.shifts, ctypes.c_void_p).value
    u = ctypes.c_uint64
    fn = ctypes.CFUNCTYPE(u, u, u, u, u, u, ctypes.POINTER(u))
    actual = u()
    count = 0
    for i, (op, d, w, n) in enumerate(cases):
        call = fn(base_addr+32*i)
        for x in values:
            counts = [*range(128), 2**64-1] if n is None else [n]
            for raw in counts:
                v = raw if d == 3 else x
                signed = v if v < 2**63 else v-2**64
                k = raw % 64
                y = {"Shl": v << k, "Shr": v >> k, "Sar": signed >> k,
                     "Rorx": (v >> k) | (v << (64-k))}[op] % 2**64
                flags = (raw % 16) << 28
                if call(x, raw, flags, 0, 0, ctypes.byref(actual)) != y or actual.value != flags:
                    raise ValueError((op, d, x, raw, flags))
                count += 1
    print(f"Checked {count} native results and NZCV", flush=True)
    start = ctypes.cast(lib.via_carry, ctypes.c_void_p).value
    pair = ctypes.CFUNCTYPE(u, u, u)
    mask = 2**64 - 1
    for i, (n, _) in enumerate(rotations):
        call = pair(start+16*i)
        k = n % 64
        for x in values:
            for y in values:
                carry, low = divmod(x+y, 2**64)
                rotated = (low >> k) | (low << (64-k))
                if call(x, y) != ((rotated+carry) & mask):
                    raise ValueError(("ADD/RORX/ADC", x, y, n))
    print(f"Checked {len(rotations)*len(values)**2} native carry paths", flush=True)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    project = json.loads((here/"antt-project.json").read_text())
    project["mounts"] = {k: str((here/v).resolve()) for k, v in project["mounts"].items()}
    for module in ("Machine", "Instructions", "Loaded"):
        rel = f"specs/{module}.antt"
        if (base/"build/mounts/assembler/src"/rel).read_bytes() != (base/"compiler/backend/x86/assembler"/rel).read_bytes():
            raise ValueError(f"stale machine mount: {module}")
    (root/"antt-project.json").write_text(json.dumps(project))
    (root/"src").mkdir()
    path = root/"src/Lib.antt"
    rows = compile_emitter(root)
    cases, model = probes(rows, (here/"src/Lib.antt").read_text())
    run(root, cases)
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", "src"]
    path.write_text(model)
    subprocess.run(cmd, cwd=root, check=True)
    targets = []
    for old, new, label in [
        ("(run regs)) direct carry", "(run regs)) false carry", "append-rotate"),
        ("(ShiftImm Sar r n) 0 0 s).flags ≡ false", "(ShiftImm Sar r n) 0 0 s).flags ≡ true", "drop-carry"),
        ("(w / 1024 % 64 ≡ cond (eqb op 8) (63 - k) 63)",
         "(w / 1024 % 64 ≡ cond (eqb op 8) (62 - k) 63)", "alias-fields"),
    ]:
        if model.count(old) != 1:
            raise ValueError(old)
        model = model.replace(old, new)
        targets.append(label)
    for label, flip in [("shl-rdi", 65536), ("shr-rcx", 1), ("sar-rsi", 1024),
                        ("imm-rorx-255", 1024), ("imm-shl-63", 65536),
                        ("imm-shr-128", 32), ("imm-sar-64", 1)]:
        match = re.search(rf"^pub {label} : .* (\d+)$", model, re.M)
        model = model.replace(match[0], match[0].replace(match[1], str(int(match[1]) ^ flip)))
        targets.append(label)
    path.write_text(model)
    p = subprocess.run(cmd, cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for target in targets:
        if p.returncode != 1 or f"in `{target}`" not in p.stdout:
            raise ValueError((target, p.stdout[:500]))
        print("Rejected", target)
