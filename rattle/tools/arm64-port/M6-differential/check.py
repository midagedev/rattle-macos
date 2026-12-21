# SPDX-License-Identifier: Apache-2.0
"""Generate the same bounded integer programs for rustc and Rattle."""
import argparse
import os
from pathlib import Path
import random
import re
import subprocess
import tempfile

here = Path(__file__).resolve().parent
root = here.parents[2]
runtime = root / "compiler/backend/runtime/darwin"
cli = argparse.ArgumentParser()
cli.add_argument("--seed", type=int, default=211226)
cli.add_argument("--backend", choices=["quick", "mir", "native", "baseline"], default="quick")
args = cli.parse_args()
rng = random.Random(args.seed)
compiler = Path(os.environ["RATTLE_BIN"]).resolve(strict=True)


def literal(x, ty):
    bits = int(ty[1:])
    x %= 1 << bits
    if ty.startswith("i") and x >= 1 << (bits - 1):
        x -= 1 << bits
        if x == -(1 << (bits - 1)):
            return ty + "::MIN"
    return f"{x}{ty}"


def expression(ty):
    value = "x"
    for _ in range(5):
        op = rng.choice(["wrapping_add", "wrapping_mul", "wrapping_sub", "wrapping_shl",
                         "wrapping_shr", "xor", "and", "or", "branch"])
        rhs = rng.choice(["y", literal(rng.getrandbits(64), ty)])
        if op in {"xor", "and", "or"}:
            symbol = {"xor": "^", "and": "&", "or": "|"}[op]
            value = f"({value} {symbol} {rhs})"
        elif op == "branch":
            value = f"(if x < y {{ {value} }} else {{ {rhs} }})"
        else:
            value = f"{value}.{op}({'count' if op.startswith('wrapping_sh') else rhs})"
    return value


functions = []
calls = []
for ty in ["u32", "i32", "u64", "i64"]:
    bits = int(ty[1:])
    edge = 1 << (bits - 1)
    inputs = [0, 1, -1, 2, -2, edge, edge-1, edge+1] + [rng.getrandbits(bits) for _ in range(8)]
    for case in range(8):
        name = f"case{len(functions)}"
        native = args.backend == "native"
        body = expression(ty)
        if native:
            simple = ["x ^ y", "if x < y { x } else { y }", "(x | y) & (x ^ y)"]
            body = simple[case] if case < len(simple) else body.replace("count", f"{bits-1}u32")
        extra = "" if native else ", count: u32"
        functions.append(f"#[inline(never)]\nfn {name}(x: {ty}, y: {ty}{extra}) -> {ty} {{ {body} }}")
        for i, x in enumerate(inputs):
            y = inputs[(i + 3) % len(inputs)]
            count = [0, 1, bits-1, bits, bits+1, 2*bits, 127, 4294967295][i % 8]
            arg = "" if native else f", {count}u32"
            calls.append((name, ty, f"{name}({literal(x,ty)}, {literal(y,ty)}{arg})"))

with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    shared = "\n".join(functions)
    rust = work/"oracle.rs"
    rust.write_text(shared + '\nfn main() {\n' +
                    ''.join(f'println!("{{}}", {call});\n' for _, _, call in calls) + '}\n')
    subprocess.run([os.environ.get("RUSTC", "rustc"), "--edition=2021", "-Awarnings",
                    "-C", "overflow-checks=yes", rust, "-o", work/"oracle"], check=True)
    expected = subprocess.check_output([work/"oracle"], text=True, timeout=20).splitlines()
    lines = []
    for (name, ty, call), want in zip(calls, expected, strict=True):
        lines.append(f"if {call} != {literal(int(want),ty)} {{ return {int(name[4:])+1}; }}")
    source = work/"program.rt"
    source.write_text('#![targets("aarch64-macos")]\n' + shared + '\nfn main() -> u8 {\n' +
                      '\n'.join(lines) + '\n0\n}\n')
    modes = ["baseline"] if args.backend == "baseline" else ["baseline", args.backend]
    for mode in modes:
        out = work/mode
        obj = out.with_suffix(".o")
        flags = {"quick": [], "baseline": ["--baseline"], "mir": ["-O3", "--whole-program"], "native": ["-O3", "--whole-program"]}[mode]
        cmd = [compiler, "build", "--unproved", "--target", "aarch64-macos", "--threads", "2",
               "--notes", *flags, "--crate-name", "app", "--output", obj, "--library-crates",
               "core", f"core={root}/library/core/src/lib.rt", f"app={source},core"]
        build = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, timeout=1200)
        if build.returncode:
            raise SystemExit(build.stderr.decode(errors="replace"))
        if mode == "mir" and b"experimental ARM64 O3 MIR:" not in build.stderr:
            raise ValueError("missing MIR optimization diagnostic")
        if mode == "native":
            counts = re.findall(rb"native selection, (\d+) optimized machine functions", build.stderr)
            if len(counts) != 1 or int(counts[0]) < 2:
                raise ValueError(f"missing native candidates: {counts}")
            print(f"native selection reported {int(counts[0])} replacements", flush=True)
        fallback = build.stderr.count(b"is left to the baseline generator")
        subprocess.run(["clang", "-arch", "arm64", obj, runtime/"shim.c", runtime/"threads.c",
                        "-o", out], check=True)
        result = subprocess.run([out], capture_output=True, timeout=30)
        if result.returncode or result.stderr or result.stdout:
            index = result.returncode - 1
            failed = functions[index] if 0 <= index < len(functions) else result.stderr
            raise SystemExit(f"seed {args.seed}, {mode} exit {result.returncode}: {failed}")
        notes = f", {fallback} fallback notes" if mode == "quick" else ""
        print(f"seed {args.seed}, {mode}: {len(calls)} rustc results matched{notes}", flush=True)
