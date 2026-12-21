# SPDX-License-Identifier: Apache-2.0
"""Integer CMOV and SET after a comparison, excluding parity conditions."""
import ctypes
import platform
import subprocess

from arithmetic import SIGN, VALUES
from logic import HOMES

CC = {"Equal": 0, "NotEqual": 1, "AboveOrEqual": 2, "Below": 3,
      "Above": 8, "BelowOrEqual": 9, "GreaterOrEqual": 10, "Less": 11,
      "Greater": 12, "LessOrEqual": 13}


def harness(text, instruction, extract, names):
    regs = ",".join(f"Register::{r}" for r in names)
    conditions = ",".join(f"Condition::{cc}" for cc in CC)
    return ("#[derive(Clone, Copy)]\n" + extract(instruction, "pub enum Condition ")
            + extract(text, r"fn set\(") + extract(text, r"fn cmov\(") + f"""
use data::Select;
fn selections() {{
    for cc in [{conditions}] {{
        for d in [{regs}] {{
            let mut mode = Flags::SubLike;
            let mut out = Vec::new();
            for n in [None, {','.join(f'Some(Register::{r})' for r in names)}] {{
                out.clear();
                match n {{
                    None => set(&mut out, &mut mode, cc, d),
                    Some(src) => cmov(&mut out, &mut mode, cc, d, src),
                }}
                assert!(matches!(mode, Flags::SubLike));
                assert_eq!(out.len() % 4, 0);
                for bytes in out.chunks_exact(4) {{
                    print!("{{}} ", u32::from_le_bytes(bytes.try_into().unwrap()));
                }}
                println!();
            }}
        }}
    }}
}}
""")


def run(tmp, model, names):
    rows = iter(subprocess.check_output([tmp/"emit", "select"], text=True).splitlines())
    assembly = [".text", ".globl _selectprobe", "_selectprobe:"]
    cases = []
    for cc, k in CC.items():
        label = f"holds-{k}"
        model += f"""
pub {label} : Compatible {cc} {k}
unfolding xor
{label} x y a b = grind

pub inverse-{k} : (x y : ℕ) → x < 2 ^ 64 → y < 2 ^ 64 →
    test {cc} (compared x y) ≡ not (decision {k ^ 1} x y)
unfolding xor
inverse-{k} x y a b = grind
"""
        for dst, d in zip(names, [*HOMES, 16]):
            for src, n in zip([None, *names], [None, *HOMES, 17]):
                code = list(map(int, next(rows).split()))
                expected = []
                if n is None:
                    expected.append(0x1A9F07F1 + ((k ^ 1) << 12))
                if src == "Rsp":
                    expected.append(0x910003F1)
                if dst == "Rsp":
                    expected.append(0x910003F0)
                if n is None:
                    expected.append(0xB3401E20 + d)
                else:
                    expected.append(0x9A800000 + (d << 16) + (k << 12) + (n << 5) + d)
                if dst == "Rsp":
                    expected.append(0x9100021F)
                if code != expected:
                    raise ValueError((cc, dst, src, code, expected))
                if d == 0 and n in (None, 0, 1):
                    cases.append((k, n))
                    assembly.append("cmp x0,x1")
                    assembly.extend(f".long {w}" for w in code)
                    assembly.append("ret")
                    assembly.append(".balign 16")
                    if n is None:
                        model += f"""
pub set-{k} : AfterCmp (Set {cc} Rdi) (set-byte {code[0]} {code[1]})
set-{k} = set-ok {cc} Rdi {code[0]} {code[1]} omega refl refl refl inverse-{k}
"""
                    else:
                        model += f"""
pub cmov-{k}-{n} : AfterCmp (Cmov {cc} Rdi {src}) (choose {code[0]})
cmov-{k}-{n} = choose-ok {cc} Rdi {src} {code[0]} omega omega refl refl refl refl refl {label}
"""
    if next(rows, None) is not None:
        raise ValueError("unexpected extra selection output")
    print("Matched 2720 SET and CMOV sequences", flush=True)
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        print("Native selection execution skipped outside Apple Silicon macOS", flush=True)
        return model
    (tmp/"select.s").write_text("\n".join(assembly)+"\n")
    subprocess.run(["clang", "-arch", "arm64", "-dynamiclib", "select.s",
                    "-o", "select.dylib"], cwd=tmp, check=True)
    lib = ctypes.CDLL(str(tmp/"select.dylib"))
    addr = ctypes.cast(lib.selectprobe, ctypes.c_void_p).value
    call = ctypes.CFUNCTYPE(*([ctypes.c_uint64]*3))
    for i, (k, n) in enumerate(cases):
        result = call(addr+16*i)
        for x in VALUES:
            for y in VALUES:
                a = x if x < SIGN else x-2**64
                b = y if y < SIGN else y-2**64
                take = {0: x == y, 1: x != y, 2: x >= y, 3: x < y, 8: x > y,
                        9: x <= y, 10: a >= b, 11: a < b, 12: a > b, 13: a <= b}[k]
                target = ((x & ~255) + take) if n is None else (y if take and n else x)
                if result(x, y) != target:
                    raise ValueError((k, n, x, y))
    print(f"Checked {len(cases)*len(VALUES)**2} native SET and CMOV cases", flush=True)
    return model
