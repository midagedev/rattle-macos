# SPDX-License-Identifier: Apache-2.0
"""Exercise ARM64 register ADC/SBB carry normalization and chaining."""
import ctypes
import platform
import re
import subprocess

from arithmetic import VALUES, SIGN, expected as seed_result
from constants import ALL
from logic import HOMES

DIRECT = ("AddLike", "Logic")
INVERSE = ("SubLike", "Float")
OPCODES = {"Adc": 0xBA000000, "Sbb": 0xFA000000}


def harness(text, flags, extract, names):
    if "AluOp::Adc | AluOp::Sbb => with_carry(out, flags, op, r, from)," not in text:
        raise ValueError("review carry dispatch")
    regs = ",".join(f"Register::{r}" for r in names)
    modes = ",".join(f"Flags::{m}" for m in DIRECT + INVERSE)
    cfinv = re.search(r"^pub const CFINV: .*;", flags, re.M).group()
    methods = extract(flags, r"    pub fn condition\(")
    return (extract(text, r"fn with_carry\(") + extract(flags, r"fn unknown\(")
            + extract(flags, r"fn no_parity\(") + cfinv + "\n#[derive(Clone, Copy, PartialEq, Eq)]\n"
            + extract(flags, "pub enum Flags ") + "\nimpl Flags {\n" + methods + f"""
fn chain_probes() {{
    for d in [{regs}] {{
        for n in [{regs}] {{
            for mode in [{modes}] {{
                for op in [AluOp::Adc, AluOp::Sbb] {{
                    let mut out = Vec::new();
                    let mut flags = mode;
                    with_carry(&mut out, &mut flags, op, d, Reg(n));
                    print!("{{}}", match flags {{
                        Flags::AddLike => "add", Flags::SubLike => "sub",
                        _ => panic!("bad carry output"),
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
}}
""")


def expected(adding, x, y, cf):
    a = x if x < SIGN else x-2**64
    b = y if y < SIGN else y-2**64
    t = x+y+cf if adding else x-y-cf
    signed = a+b+cf if adding else a-b-cf
    carry = t > ALL if adding else t >= 0
    z = t & ALL
    flags = (z >> 63)*8 + (z == 0)*4 + carry*2 + int(not -SIGN <= signed < SIGN)
    return z, flags


def run(tmp, model, names, seeds):
    emitted = {}
    rows = iter(subprocess.check_output([tmp/"emit", "carry"], text=True).splitlines())
    cases = []
    asm = [".text", ".globl _chainprobe", "_chainprobe:"]
    for dst, d in zip(names, [*HOMES, 16]):
        for src, n in zip(names, [*HOMES, 17]):
            for mode in DIRECT + INVERSE:
                for op, base in OPCODES.items():
                    after, *words = next(rows).split()
                    code = list(map(int, words))
                    adding = op == "Adc"
                    direct = mode in DIRECT
                    expected_code = []
                    if src == "Rsp":
                        expected_code.append(0x910003F1)
                    if dst == "Rsp":
                        expected_code.append(0x910003F0)
                    if direct != adding:
                        expected_code.append(0xD500401F)
                    word = base + n*65536 + d*32 + d
                    expected_code.append(word)
                    if dst == "Rsp":
                        expected_code.append(0x9100021F)
                    if code != expected_code or after != ("add" if adding else "sub"):
                        raise ValueError((dst, src, mode, op, code, after))
                    if mode == "AddLike" and "Rsp" not in (dst, src):
                        label = f"chain-{op.lower()}-{dst.lower()}-{src.lower()}"
                        model += f"""
pub {label} : Continues (Alu {op} {dst} (Reg {src})) {word} {str(adding).lower()}
{label} = next-{op.lower()} {dst} {src} {word}
    (refl, refl, refl, refl, refl, omega, omega)
"""
                    if d == 0 and n in (0, 1) and mode in ("AddLike", "SubLike"):
                        emitted[op, direct, n] = code
                        cases.append((adding, direct, n))
                        for flags in (False, True):
                            asm.append("cmn x2,x3" if direct else "cmp x2,x3")
                            asm.extend(f".long {word}" for word in code)
                            if flags:
                                asm.extend(["mrs x0,nzcv", "lsr x0,x0,#28"])
                            asm.extend(["ret", ".balign 32"])
    if next(rows, None) is not None:
        raise ValueError("unexpected extra carry output")
    print("Matched 2048 register carry sequences and flag modes", flush=True)
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        print("Native carry execution skipped outside Apple Silicon macOS", flush=True)
        return model
    # Each three-instruction path reuses X0 after every write. The final
    # carry consumer reads X0 twice. CFINV may appear at either boundary.
    paths = []
    asm.extend([".globl _paths", "_paths:"])
    for seed, first in seeds.items():
        for middle in OPCODES:
            for last in OPCODES:
                code = first + emitted[middle, seed == "Add", 1] + emitted[last, middle == "Adc", 0]
                paths.append((seed, middle, last))
                for flags in (False, True):
                    asm.extend(f".long {word}" for word in code)
                    if flags:
                        asm.extend(["mrs x0,nzcv", "lsr x0,x0,#28"])
                    asm.extend(["ret", ".balign 32"])
    (tmp/"chains.s").write_text("\n".join(asm)+"\n")
    subprocess.run(["clang", "-arch", "arm64", "-dynamiclib", "chains.s",
                    "-o", "chains.dylib"], cwd=tmp, check=True)
    lib = ctypes.CDLL(str(tmp/"chains.dylib"))
    addr = ctypes.cast(lib.chainprobe, ctypes.c_void_p).value
    call = ctypes.CFUNCTYPE(*([ctypes.c_uint64]*5))
    for i, (adding, direct, n) in enumerate(cases):
        result, nzcv = call(addr+64*i), call(addr+64*i+32)
        for cf in (0, 1):
            # CMN ALL,cf sets C=cf. CMP 0,cf sets C=not cf.
            seed = ALL if direct else 0
            for x in VALUES:
                for y in VALUES:
                    actual = result(x, y, seed, cf), nzcv(x, y, seed, cf)
                    if actual != expected(adding, x, y if n else x, cf):
                        raise ValueError((adding, direct, n, x, y, cf))
    print(f"Checked {len(cases)*2*len(VALUES)**2} native carry results and NZCV", flush=True)
    addr = ctypes.cast(lib.paths, ctypes.c_void_p).value
    pair = ctypes.CFUNCTYPE(*([ctypes.c_uint64]*3))
    for i, (seed, middle, last) in enumerate(paths):
        result, nzcv = pair(addr+64*i), pair(addr+64*i+32)
        for x in VALUES:
            for y in VALUES:
                a, f = seed_result(seed, x, y)
                b, g = expected(middle == "Adc", a, y, ((f >> 1) & 1) ^ (seed != "Add"))
                target = expected(last == "Adc", b, b, ((g >> 1) & 1) ^ (middle != "Adc"))
                if (result(x, y), nzcv(x, y)) != target:
                    raise ValueError((seed, middle, last, x, y))
    print(f"Checked {len(paths)*len(VALUES)**2} paths with emitted carry producers", flush=True)
    return model
