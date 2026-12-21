# SPDX-License-Identifier: Apache-2.0
"""Generate identical scalar leaves for rustc and the archive compiler."""
import os
import subprocess

# name, signature, result, body, expected native selection
cases = [
    ("mask64", "x: u64", "u64", "x ^ 0x8000000012345678", True),
    ("invert32", "x: u32", "u32", "!x", True),
    ("invert_signed", "x: i32", "i32", "!x", True),
    ("bias", "x: i64", "i64", "x ^ -37", True),
    ("arithmetic", "x: i64", "i64", "x >> 5", True),
    ("threshold", "x: i32", "i32", "if x < -1 { x } else { !x }", True),
    ("less", "x: i32, y: i32", "i32", "if x < y { x } else { y }", True),
    ("greater", "x: i64, y: i64", "i64", "if x > y { x } else { y }", True),
    ("le", "x: i64, y: i64", "i64", "if x <= y { x } else { y }", True),
    ("ge", "x: i32, y: i32", "i32", "if x >= y { x } else { y }", True),
    ("xor_signed", "x: i32, y: i32", "i32", "x ^ y", True),
    ("three", "x: i32, y: i32, z: i32", "i32", "x ^ y ^ z", True),
    ("four", "x: u64, y: u64, z: u64, a: u64", "u64", "(x ^ y) | (z & a)", True),
    ("five", "x: i32, y: i32, z: i32, a: i32, b: i32", "i32", "((x ^ y) & z) | (a ^ b)", True),
    ("six", "x: u64, y: u64, z: u64, a: u64, b: u64, c: u64", "u64", "((x | y) & (z ^ a)) ^ (b | c)", True),
    ("seven", "x: i32, y: i32, z: i32, a: i32, b: i32, c: i32, d: i32", "i32", "x ^ y ^ z ^ a ^ b ^ c ^ d", False),
    ("quotient", "x: i64, y: i64", "i64", "x / y", False),
    ("widen_signed", "x: i32", "i64", "x as i64", True),
    ("widen_unsigned", "x: u32", "u64", "x as u64", True),
    ("mixed_signed", "x: i32, y: i64", "i64", "(x as i64) ^ y", True),
    ("mixed_unsigned", "x: u32, y: u64", "u64", "y | (x as u64)", True),
    ("reverse", "x: i64", "i64", "-1 - x", True),
    ("clz32", "x: u32", "u32", "x.leading_zeros()", True),
    ("clz64", "x: u64", "u64", "x.leading_zeros() as u64", True),
    ("ctz32", "x: u32", "u32", "x.trailing_zeros()", True),
    ("ctz64", "x: u64", "u64", "x.trailing_zeros() as u64", True),
    ("swap32", "x: i32", "i32", "x.swap_bytes()", True),
    ("swap64", "x: u64", "u64", "x.swap_bytes()", True),
    ("pop32", "x: u32", "u32", "x.count_ones()", True),
    ("pop64", "x: u64", "u64", "x.count_ones() as u64", True),
    ("pop_signed", "x: i32", "i32", "x.count_ones() as i32", True),
    ("halfword", "x: u64, y: u32", "u32", "((x >> (y * 16)) & 0xffff) as u32", True),
    ("change_sign", "x: u32", "i64", "x as i64", False),
]


def generate(work):
    leaves = []
    calls = []
    for name, signature, result, body, _ in cases:
        ty = signature.split(",")[0].split()[-1]
        leaves.append(f"#[inline(never)]\nfn {name}({signature}) -> {result} {{ {body} }}")
        values = [f"{ty}::MIN", f"{ty}::MAX", f"0{ty}", f"1{ty}", f"57{ty}"]
        if ty.startswith("i"):
            values.extend([f"-1{ty}", f"-7{ty}"])
        if name.startswith(("clz", "ctz", "swap", "pop", "halfword")):
            values.extend([f"0x12345678{ty}", f"0x40000000{ty}", f"0x100{ty}"])
            if ty == "u64":
                values.extend(["0x8000000000000000u64", "0x8e3d5139f508ee48u64"])
        for i, x in enumerate(values):
            args = [x]
            if "," in signature:
                y = values[(i + 1) % len(values)]
                right = signature.split(",")[1].split()[-1]
                if right != ty:
                    y = f"{right}::MAX" if i % 2 else f"{right}::MIN"
                if name == "halfword":
                    y = f"{i % 4}u32"
                if name == "quotient" and i == 1:
                    y = "-3i64"
                args.append(y)
            for j in range(2, len(signature.split(","))):
                args.append(values[(i+j) % len(values)] if i else f"{17*j+1}{ty}")
            call = f"{name}({', '.join(args)})"
            # Demand canonical sign extension at the internal ABI boundary.
            calls.append(f"({call} as i64)" if result == "i32" else call)
    shared = "\n".join(leaves)
    rust = work / "oracle.rs"
    rust.write_text(shared + "\nfn main() {\n" +
                    "".join(f'println!("{{}}", {call});\n' for call in calls) + "}\n")
    exe = work / "oracle"
    subprocess.run([os.environ.get("RUSTC", "rustc"), "--edition=2021", "-C",
                    "overflow-checks=yes", rust, "-o", exe], check=True)
    results = subprocess.check_output([exe], text=True, timeout=20).splitlines()
    checks = []
    # 42 is success. No failed comparison may return it, even as we add cases.
    for i, (call, value) in enumerate(zip(calls, results, strict=True), 10):
        status = i + int(i >= 42)
        if status > 255:
            raise ValueError("split the fixture before exhausting u8 failure codes")
        if value == str(-(1 << 63)):
            value = "i64::MIN"
        checks.append(f"    if {call} != {value} {{ return {status}; }}")
    return shared, "\n".join(checks)
