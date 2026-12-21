# SPDX-License-Identifier: Apache-2.0
"""Generate identical scalar leaves for rustc and the archive compiler."""
import os
import subprocess

# name, signature, body, expected native selection
cases = [
    ("mask64", "x: u64", "x ^ 0x8000000012345678", True),
    ("invert32", "x: u32", "!x", True),
    ("invert_signed", "x: i32", "!x", True),
    ("bias", "x: i64", "x ^ -37", True),
    ("arithmetic", "x: i64", "x >> 5", True),
    ("threshold", "x: i32", "if x < -1 { x } else { !x }", True),
    ("less", "x: i32, y: i32", "if x < y { x } else { y }", True),
    ("greater", "x: i64, y: i64", "if x > y { x } else { y }", True),
    ("le", "x: i64, y: i64", "if x <= y { x } else { y }", True),
    ("ge", "x: i32, y: i32", "if x >= y { x } else { y }", True),
    ("xor_signed", "x: i32, y: i32", "x ^ y", True),
    ("three", "x: i32, y: i32, z: i32", "x ^ y ^ z", False),
    ("quotient", "x: i64, y: i64", "x / y", False),
]


def generate(work):
    leaves = []
    calls = []
    for name, signature, body, _ in cases:
        ty = signature.split(",")[0].split()[-1]
        leaves.append(f"#[inline(never)]\nfn {name}({signature}) -> {ty} {{ {body} }}")
        values = [f"{ty}::MIN", f"{ty}::MAX", f"0{ty}", f"1{ty}", f"57{ty}"]
        if ty.startswith("i"):
            values.extend([f"-1{ty}", f"-7{ty}"])
        for i, x in enumerate(values):
            args = [x]
            if "," in signature:
                y = values[(i + 1) % len(values)]
                if name == "quotient" and i == 1:
                    y = "-3i64"
                args.append(y)
            if "z:" in signature:
                args.append("42i32")
            call = f"{name}({', '.join(args)})"
            # Demand canonical sign extension at the internal ABI boundary.
            calls.append(f"({call} as i64)" if ty == "i32" else call)
    shared = "\n".join(leaves)
    rust = work / "oracle.rs"
    rust.write_text(shared + "\nfn main() {\n" +
                    "".join(f'println!("{{}}", {call});\n' for call in calls) + "}\n")
    exe = work / "oracle"
    subprocess.run([os.environ.get("RUSTC", "rustc"), "--edition=2021", "-C",
                    "overflow-checks=yes", rust, "-o", exe], check=True)
    results = subprocess.check_output([exe], text=True, timeout=20).splitlines()
    checks = []
    for i, (call, value) in enumerate(zip(calls, results, strict=True), 10):
        if value == str(-(1 << 63)):
            value = "i64::MIN"
        checks.append(f"    if {call} != {value} {{ return {i}; }}")
    return shared, "\n".join(checks)
