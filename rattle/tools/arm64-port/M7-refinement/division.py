# SPDX-License-Identifier: Apache-2.0
"""Exercise the quotient and remainder emitted by divide()."""
import ctypes
import platform
import re
import subprocess

from arithmetic import SIGN, VALUES
from logic import HOMES


def harness(text, extract, names):
    for arm in ("Div(r) => divide(out, flags, r, false),",
                "Idiv(r) => divide(out, flags, r, true),"):
        if text.count(arm) != 1:
            raise ValueError(arm)
    arm, = re.findall(r"^        Cqo => word\(out, (data::asr_imm.*)\),$", text, re.M)
    regs = ",".join(f"Register::{r}" for r in names)
    return extract(text, r"fn divide\(") + f"""
use data::TwoSource;
fn divisions() {{
    println!("{{}}", {arm});
    for n in [{regs}] {{
        for signed in [false, true] {{
            let mut out = Vec::new();
            let mut flags = Flags::SubLike;
            divide(&mut out, &mut flags, n, signed);
            assert!(matches!(flags, Flags::Unknown));
            assert_eq!(out.len() % 4, 0);
            for bytes in out.chunks_exact(4) {{
                print!("{{}} ", u32::from_le_bytes(bytes.try_into().unwrap()));
            }}
            println!();
        }}
    }}
}}
"""


def run(tmp, model, names):
    rows = iter(subprocess.check_output([tmp/"emit", "divisions"], text=True).splitlines())
    asm = [".text", ".globl _divisions", "_divisions:"]
    cqo = int(next(rows))
    model += f"""
pub cqo-word : {cqo} ≡ raw (prefix true true) 63 1 6 2
cqo-word = refl

pub cqo-step : (s : Core) (regs : ℕ → ℕ) → Matches s regs →
    s.register Rax < 2 ^ 64 →
    Matches (execute Cqo 0 0 s) (step (decode {cqo}) regs)
unfolding signed_shr
cqo-step s regs agree small j = grind_qf (agree Rax, agree j)
"""
    cases = []
    for src, n in zip(names, [*HOMES, 17]):
        for signed in (False, True):
            code = list(map(int, next(rows).split()))
            expected = [0x910003F1] if src == "Rsp" else []
            expected += [0x9AC008D0 + (signed << 10) + (n << 16),
                         0x9B009A02 + (n << 16), 0xAA1003E6]
            if code != expected:
                raise ValueError((src, signed, code, expected))
            if not signed and src not in ("Rsp", "Rdx"):
                label = f"div-{src.lower()}"
                model += f"""
pub {label} : (s : Core) (regs : ℕ → ℕ) → Matches s regs →
    s.register Rdx ≡ 0 → 0 < s.register {src} →
    Matches (execute (Div {src}) 0 0 s) (quotient-step {code[0]} {code[1]} {code[2]} regs)
{label} s regs agree clear positive j =
    let rem = (unsigned-msub (s.register Rax) (s.register {src}) positive).1 in
    grind (agree Rax, agree {src}, agree j, no-temp j, rem)
"""
            if signed and src != "Rsp":
                label = f"idiv-{src.lower()}"
                model += f"""
pub {label} : (s : Core) (regs : ℕ → ℕ) → Matches s regs →
    s.register Rax < 2 ^ 64 → s.register {src} < 2 ^ 64 → 0 < s.register {src} →
    Matches (execute (Idiv {src}) 0 0 s) (signed-step-div {code[0]} {code[1]} {code[2]} regs)
{label} s regs agree a b positive j =
    let rem = signed-msub (s.register Rax) (s.register {src}) a b positive in
    grind (agree Rax, agree {src}, agree j, no-temp j, rem)
"""
                if src == "Rsi":
                    model += f"""
pub cqo-idiv : (s : Core) (regs : ℕ → ℕ) → Matches s regs →
    s.register Rax < 2 ^ 64 → s.register Rsi < 2 ^ 64 → 0 < s.register Rsi →
    Matches (execute (Idiv Rsi) 0 0 (execute Cqo 0 0 s))
        (signed-step-div {code[0]} {code[1]} {code[2]} (step (decode {cqo}) regs))
cqo-idiv s regs agree a b pos-divisor =
    idiv-rsi (execute Cqo 0 0 s) (step (decode {cqo}) regs)
        (cqo-step s regs agree a) a b pos-divisor
"""
            if n not in (0, 1, 6):
                continue
            for remainder in (False, True):
                cases.append((signed, remainder, n == 6))
                asm += ["mov x6,x0", f".long {cqo}" if signed else "mov x2,xzr"]
                if n != 6:
                    asm.append(f"mov x{n},x1")
                asm.extend(f".long {w}" for w in code)
                asm += ["mov x0,x2" if remainder else "mov x0,x6", "ret", ".balign 32"]
    if next(rows, None) is not None:
        raise ValueError("unexpected extra division output")
    print("Matched 32 division sequences", flush=True)
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        print("Native division skipped outside Apple Silicon macOS", flush=True)
        return model
    (tmp/"division.s").write_text("\n".join(asm)+"\n")
    subprocess.run(["clang", "-arch", "arm64", "-dynamiclib", "division.s",
                    "-o", "division.dylib"], cwd=tmp, check=True)
    lib = ctypes.CDLL(str(tmp/"division.dylib"))
    addr = ctypes.cast(lib.divisions, ctypes.c_void_p).value
    call = ctypes.CFUNCTYPE(*([ctypes.c_uint64]*3))
    count = 0
    for i, (signed, remainder, same) in enumerate(cases):
        result = call(addr+32*i)
        for x in VALUES:
            for y in VALUES:
                a, b = x, x if same else y
                if signed:
                    a = a if a < SIGN else a-2**64
                    b = b if b < SIGN else b-2**64
                if not b or (signed and a == -SIGN and b == -1):
                    continue
                q = abs(a) // abs(b)
                if (a < 0) != (b < 0):
                    q = -q
                if result(x, y) != ((a-q*b if remainder else q) % 2**64):
                    raise ValueError((i, x, y))
                count += 1
    print(f"Checked {count} native division cases", flush=True)
    return model
