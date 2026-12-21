# SPDX-License-Identifier: Apache-2.0
"""Exercise each signed-i32 mask through the assembler's logic helper."""
import ctypes
import operator
import platform
import subprocess

from constants import ALL, masks

OPS = {"And": (0xF2000000, operator.and_), "Or": (0xB2000000, operator.or_),
       "Xor": (0xD2000000, operator.xor)}
HOMES = [6, 3, 2, 19, 29, 1, 0, 4, 5, 7, 8, 20, 21, 28, 27]


def harness(text, instruction, extract, names):
    if "AluOp::And | AluOp::Or | AluOp::Xor => logic(out, flags, op, r, from)," not in text:
        raise ValueError("review logical immediate dispatch")
    registers = ",".join(f"Register::{name}" for name in names if name != "Rsp")
    return extract(instruction, "pub enum AluOp ") + extract(text, r"fn logic\(") + f"""
use data::Logic;
enum Flags {{ Unknown, Logic }}
fn operand(_: &mut Vec<u8>, _: Source) -> u32 {{
    panic!("representable logical constant unexpectedly used register fallback")
}}
fn probes() {{
    for line in std::io::stdin().lines() {{
        let n = line.unwrap().parse().unwrap();
        for r in [{registers}] {{
            for op in [AluOp::And, AluOp::Or, AluOp::Xor] {{
                let mut out = Vec::new();
                let mut flags = Flags::Unknown;
                logic(&mut out, &mut flags, op, r, Imm(n));
                assert!(matches!(flags, Flags::Logic));
                assert_eq!(out.len() % 4, 0);
                for bytes in out.chunks_exact(4) {{
                    print!("{{}} ", u32::from_le_bytes(bytes.try_into().unwrap()));
                }}
                println!();
            }}
        }}
    }}
}}
"""


def run(tmp, model):
    values = {v: field for v, (field, _) in masks().items()
              if v < 2**31 or v >= 2**64-2**31}
    if len(values) != 992:
        raise ValueError("unexpected signed-i32 logical mask count")
    inputs = "".join(f"{v if v < 2**31 else v-2**64}\n" for v in values)
    rows = iter(subprocess.check_output([tmp/"emit", "logic"], input=inputs, text=True).splitlines())
    assembly = [".text", ".globl _logicprobe", "_logicprobe:"]
    cases = []
    for i, (value, field) in enumerate(values.items()):
        for d in HOMES:
            for name, (base, op) in OPS.items():
                code = list(map(int, next(rows).split()))
                expected = [base + field*1024 + d*32 + d]
                if name != "And":
                    expected.append(0xEA00001F + d*65536 + d*32)
                if code != expected:
                    raise ValueError((name, value, d, code, expected))
                if d != 0:
                    continue
                cases.append((value, op))
                for test in (False, True):
                    assembly.extend(f".long {word}" for word in code)
                    if test:
                        assembly.append("cset x0,eq")
                    assembly.extend(["ret", ".balign 16"])
                if i in (0, 1, 100, 500, 990, 991):
                    n = f"pos {value}" if value < 2**31 else f"negsuc {ALL-value}"
                    label = f"alu-{name.lower()}-{i}"
                    model += f"""
pub {label} : Refines (Alu {name} Rdi (Imm ({n}))) (alu-step {code[0]})
{label} = ({name.lower()}-imm Rdi ({n}) {code[0]}
    (transfer-mask {base} {field} Rdi ({n}) refl omega omega refl)).0
"""
    if next(rows, None) is not None:
        raise ValueError("unexpected extra logical output")
    print(f"Matched {len(cases)*len(HOMES)} logical sequences", flush=True)
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        print("Native logical execution skipped outside Apple Silicon macOS", flush=True)
        return model
    (tmp/"logic.s").write_text("\n".join(assembly)+"\n")
    subprocess.run(["clang", "-arch", "arm64", "-dynamiclib", "logic.s",
                    "-o", "logic.dylib"], cwd=tmp, check=True)
    lib = ctypes.CDLL(str(tmp/"logic.dylib"))
    addr = ctypes.cast(lib.logicprobe, ctypes.c_void_p).value
    call = ctypes.CFUNCTYPE(ctypes.c_uint64, ctypes.c_uint64)
    total = 0
    for i, (value, op) in enumerate(cases):
        result, zero = call(addr+32*i), call(addr+32*i+16)
        for x in (0, ALL, value, value ^ ALL, 1 << 63, 0x123456789ABCDEF0):
            target = op(x, value)
            if result(x) != target or zero(x) != int(target == 0):
                raise ValueError((op, value, x))
            total += 1
    print(f"Checked {total} native logical results and Z flags", flush=True)
    return model
