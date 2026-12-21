# SPDX-License-Identifier: Apache-2.0
"""Compare actual register ALU emissions, flag modes, results and NZCV."""
import ctypes
import platform
import subprocess

from logic import HOMES
from constants import ALL

OPS = {"Add": 0xAB000000, "Sub": 0xEB000000, "Cmp": 0xEB000000}
SIGN = 1 << 63
VALUES = (0, 1, 2, SIGN-1, SIGN, SIGN+1, ALL-1, ALL, 0xBADF00D012345678)


def harness(text, extract, names):
    if "AluOp::Add | AluOp::Sub | AluOp::Cmp => arith(out, flags, op, r, from)," not in text:
        raise ValueError("review arithmetic dispatch")
    regs = ",".join(f"Register::{r}" for r in names)
    return extract(text, r"fn arith\(") + f"""
use data::Arith;
fn arithmetic_probes() {{
    for d in [{regs}] {{
        for n in [{regs}] {{
            for op in [AluOp::Add, AluOp::Sub, AluOp::Cmp] {{
                let mut out = Vec::new();
                let mut flags = Flags::Logic;
                arith(&mut out, &mut flags, op, d, Reg(n));
                print!("{{}}", match flags {{
                    Flags::AddLike => "add", Flags::SubLike => "sub",
                    Flags::Unknown => "unknown", _ => panic!("flags not set"),
                }});
                assert_eq!(out.len() % 4, 0);
                for bytes in out.chunks_exact(4) {{
                    print!(" {{}}", u32::from_le_bytes(bytes.try_into().unwrap()));
                }}
                println!();
            }}
        }}
    }}
}}
"""


def expected(name, x, y):
    signed_x = x if x < SIGN else x-2**64
    signed_y = y if y < SIGN else y-2**64
    if name == "Add":
        t, signed, carry = x+y, signed_x+signed_y, x+y > ALL
    else:
        t, signed, carry = x-y, signed_x-signed_y, x >= y
    z = t & ALL
    flags = ((z >> 63)*8 + (z == 0)*4 + carry*2 + int(not -SIGN <= signed < SIGN))
    return (x if name == "Cmp" else z), flags


def run(tmp, model, names, seeds):
    rows = iter(subprocess.check_output([tmp/"emit", "arith"], text=True).splitlines())
    cases = []
    assembly = [".text", ".globl _arithprobe", "_arithprobe:"]
    for dst, d in zip(names, [*HOMES, 31]):
        for src, n in zip(names, [*HOMES, 17]):
            for name, base in OPS.items():
                mode, *words = next(rows).split()
                code = list(map(int, words))
                compare = name == "Cmp"
                target = 31 if compare else d
                kind = "add" if name == "Add" else "sub"
                if d == 31:
                    if not compare:
                        base -= 1 << 29
                        kind = "unknown"
                    base |= 0x206000  # extended register, UXTX #0
                word = base + n*65536 + d*32 + target
                if code != ([0x910003F1] if src == "Rsp" else []) + [word] or mode != kind:
                    raise ValueError((dst, src, name, mode, code))
                if d != 31 and src != "Rsp":
                    label = f"arith-{name.lower()}-{dst.lower()}-{src.lower()}"
                    model += f"""
pub {label} : Starts (Alu {name} {dst} (Reg {src})) {word} {str(name == "Add").lower()}
{label} = start-{name.lower()} {dst} {src} {word}
    (refl, refl, refl, refl, refl, omega, omega)
"""
                if d == 0 and n == 1:
                    seeds[name] = code
                if d == 0 and n in (0, 1):
                    cases.append((name, n))
                    assembly += [f".long {word}", "ret", ".balign 16",
                                 f".long {word}", "mrs x0,nzcv", "lsr x0,x0,#28", "ret"]
    if next(rows, None) is not None:
        raise ValueError("unexpected arithmetic output")
    print("Matched 768 arithmetic sequences and flag modes", flush=True)
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        print("Native arithmetic execution skipped outside Apple Silicon macOS", flush=True)
        return model
    (tmp/"arith.s").write_text("\n".join(assembly)+"\n")
    subprocess.run(["clang", "-arch", "arm64", "-dynamiclib", "arith.s",
                    "-o", "arith.dylib"], cwd=tmp, check=True)
    lib = ctypes.CDLL(str(tmp/"arith.dylib"))
    addr = ctypes.cast(lib.arithprobe, ctypes.c_void_p).value
    call = ctypes.CFUNCTYPE(ctypes.c_uint64, ctypes.c_uint64, ctypes.c_uint64)
    for i, (name, n) in enumerate(cases):
        result, nzcv = call(addr+32*i), call(addr+32*i+16)
        for x in VALUES:
            for y in VALUES:
                if (result(x, y), nzcv(x, y)) != expected(name, x, y if n else x):
                    raise ValueError((name, n, x, y))
    print(f"Checked {len(cases)*len(VALUES)**2} native arithmetic results and NZCV", flush=True)
    return model
