# SPDX-License-Identifier: Apache-2.0
"""Typed encoder expression, arithmetic boundaries and optional packed MIR match."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
AST = HERE.parent/"M6-ast"


def source_guards():
    path = HERE.parents[2]/"compiler/backend/arm64/encode/src/imm.rt"
    text = path.read_text()
    shared = "0x1000|(value>>12)asu32"
    bodies = {
        "arith": "ifvalue<0x1000{returnSome(valueasu32);}"
                 "if(value&0xFFF)==0&&value<0x100_0000{returnSome("+shared+");}None",
        "split_arith": "ifvalue>=0x100_0000{returnNone;}"
                       "Some(Split{high:"+shared+",low:(value&0xFFF)asu32,})",
    }
    for name, expected in bodies.items():
        body, = re.findall(rf"pub fn {name}\(value: u64\) -> Option<\w+> \{{(.*?)\n\}}", text, re.S)
        if "".join(body.split()) != expected:
            raise ValueError(f"review {name} source guards")


def mir_guard(path):
    sys.path.insert(0, str(AST))
    from bridge import U32, U64, I32, functions, literal, regions
    shift = ("Binary", U64, ("BinaryOp", "Shr", ("Mode", "Strict")), U64,
             ("Input", 0, U64), literal(I32, 12))
    expected = ("Binary", U32, ("BinaryOp", "BitOr"), U32, literal(U32, 4096),
                ("Cast", U32, U64, U32, shift))
    names = {"arm64_encode::imm::arith", "arm64_encode::imm::split_arith"}
    matched = []
    for _, name, _, fn in functions(path):
        if name in names:
            trees = [tree for tree, size, call in regions(fn) if size == 3 and not call]
            if fn[3][1:] != (U64,) or trees.count(expected) != 1:
                raise ValueError(f"typed expression mismatch in {name}")
            matched.append(name)
    if sorted(matched) != sorted(names):
        raise ValueError(matched)
    print("Matched both typed MIR expressions")


CASES = {
    "strict": ("binary_value (shr strict) (int u64 (pos 4096)) (int i32 (pos 64))",
               "none", "some (int u64 (pos 4096))"),
    "overflow": ("narrow 17592186044416", "none", "some (int u32 (pos 0))"),
    "width": ("binary_value bit_or (int u32 (pos 4096)) (int u64 (pos 1))",
              "none", "some (int u32 (pos 4097))"),
    "shift": ("right 8192", "some (int u64 (pos 2))", "some (int u64 (pos 1))"),
    "flag": ("high 0", "some (int u32 (pos 4096))", "some (int u32 (pos 0))"),
    "mask": ("low 16777215", "some (int u32 (pos 4095))", "some (int u32 (pos 2047))"),
    "direct": ("arith 4095", "some (int u32 (pos 4095))", "none"),
    "aligned": ("arith 4096", "some (int u32 (pos 4097))", "some (int u32 (pos 4096))"),
    "unaligned": ("arith 4097", "none", "some (int u32 (pos 4097))"),
    "split": ("split-arith 4097", "some (int u32 (pos 4097), int u32 (pos 1))", "none"),
    "maximum": ("high 16777215", "some (int u32 (pos 8191))", "some (int u32 (pos 8192))"),
    "large": ("split-arith 16777216", "none", "some (int u32 (pos 4096), int u32 (pos 0))"),
    "wrap": ("execute (encode 0 0 1 1 1) (execute (encode 0 0 4097 0 1) 4294967295)",
             "4096", "4097"),
    "borrow": ("execute (encode 1 1 1 1 1) (execute (encode 1 1 4097 0 1) 4096)",
               "18446744073709551615", "4294967295"),
}


def proof():
    config = json.loads((HERE/"antt-project.json").read_text())
    config["mounts"] = {k: str((HERE/v).resolve()) for k, v in config["mounts"].items()}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"antt-project.json").write_text(json.dumps(config))
        (root/"src").mkdir()
        path = root/"src/Lib.antt"
        cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-cache", "--no-advice", path]
        for negative in (False, True):
            source = (HERE/"src/Lib.antt").read_text()
            for name, (lhs, good, bad) in CASES.items():
                source += f"\npub probe-{name} : {lhs} ≡ {bad if negative else good}\nprobe-{name} = refl\n"
            path.write_text(source)
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            log = p.stdout+p.stderr
            if negative:
                missing = [k for k in CASES if f"in `probe-{k}`" not in log]
                if p.returncode != 1 or missing:
                    raise ValueError((missing, log[:900]))
                print(f"Rejected {len(CASES)} typed and arithmetic mutations")
            elif p.returncode or "0 with holes" not in log:
                raise ValueError(log[:900])
            else:
                print(log)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mir", type=Path)
    parser.add_argument("--probe", type=Path)
    args = parser.parse_args()
    if args.probe and not args.mir:
        parser.error("--probe requires --mir")
    source_guards()
    if args.mir:
        mir_guard(args.mir)
    if args.probe:
        subprocess.run([sys.executable, "-B", AST/"bridge.py", args.probe, args.mir], check=True)
    proof()
