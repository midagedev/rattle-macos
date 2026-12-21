# SPDX-License-Identifier: Apache-2.0
"""Check the actual MUL, UMULH and scratch-copy sequence."""
import ctypes
import platform
import subprocess

from arithmetic import VALUES
from logic import HOMES


def harness(text, extract, names):
    for arm in ("Imul(r, from) => imul(out, flags, r, from),",
                "Mul(r) => mul_wide(out, flags, r),"):
        if text.count(arm) != 1:
            raise ValueError(arm)
    regs = ",".join(f"Register::{r}" for r in names)
    return extract(text, r"fn imul\(") + extract(text, r"fn mul_wide\(") + f"""
use data::ThreeSource;
fn products() {{
    for n in [{regs}] {{
        for d in [None, {','.join(f'Some(Register::{r})' for r in names)}] {{
            let mut out = Vec::new();
            let mut flags = Flags::SubLike;
            match d {{
                None => mul_wide(&mut out, &mut flags, n),
                Some(dst) => imul(&mut out, &mut flags, dst, Reg(n)),
            }}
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
    rows = iter(subprocess.check_output([tmp/"emit", "products"], text=True).splitlines())
    model += "\npub no-temp : (r : Register) → eqb (home r) 16 ≡ false\n"
    model += "".join(f"no-temp {r} = refl\n" for r in names)
    asm = [".text", ".globl _products", "_products:"]
    cases = []
    for src, n in zip(names, [*HOMES, 17]):
        for dst, d in zip([None, *names], [None, *HOMES, 16]):
            code = list(map(int, next(rows).split()))
            expected = [0x910003F1] if src == "Rsp" else []
            if d is None:
                expected += [0x9BC07CD0 + (n << 16), 0x9B007CC6 + (n << 16), 0xAA1003E2]
            else:
                if dst == "Rsp":
                    expected.append(0x910003F0)
                expected.append(0x9B007C00 + (n << 16) + (d << 5) + d)
                if dst == "Rsp":
                    expected.append(0x9100021F)
            if code != expected:
                raise ValueError((src, dst, code, expected))
            if n == 17 or d == 16:
                continue
            if d is None:
                label = f"mul-{src.lower()}"
                model += f"""
pub {label} : Refines (Mul {src}) (wide-product {code[0]} {code[1]} {code[2]})
{label} s regs agree j = grind (agree Rax, agree {src}, agree j, no-temp j)
"""
            elif d == 0 and n in (0, 1):
                label = f"imul-{src.lower()}"
                model += f"""
pub {label} : Refines (Imul {dst} (Reg {src})) (low-product {code[0]})
{label} = imul-ok {dst} {src} {code[0]} refl omega omega
"""
            else:
                continue
            if n not in (0, 1, 2, 6):
                continue
            for high in ([False, True] if d is None else [False]):
                cases.append((high, n == (6 if d is None else 0)))
                if d is None:
                    asm += ["mov x6,x0", f"mov x{n},x1"] if n != 6 else ["mov x6,x0"]
                asm.extend(f".long {w}" for w in code)
                if d is None:
                    asm.append("mov x0,x2" if high else "mov x0,x6")
                asm += ["ret", ".balign 32"]
    if next(rows, None) is not None:
        raise ValueError("unexpected extra product output")
    print("Matched 272 multiplication sequences", flush=True)
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        print("Native multiplication skipped outside Apple Silicon macOS", flush=True)
        return model
    (tmp/"products.s").write_text("\n".join(asm)+"\n")
    subprocess.run(["clang", "-arch", "arm64", "-dynamiclib", "products.s",
                    "-o", "products.dylib"], cwd=tmp, check=True)
    lib = ctypes.CDLL(str(tmp/"products.dylib"))
    addr = ctypes.cast(lib.products, ctypes.c_void_p).value
    call = ctypes.CFUNCTYPE(*([ctypes.c_uint64]*3))
    for i, (high, square) in enumerate(cases):
        result = call(addr+32*i)
        for x in VALUES:
            for y in VALUES:
                a = x * (x if square else y)
                if result(x, y) != ((a >> (64 if high else 0)) % 2**64):
                    raise ValueError((i, x, y))
    print(f"Checked {len(cases)*len(VALUES)**2} native product cases", flush=True)
    return model
