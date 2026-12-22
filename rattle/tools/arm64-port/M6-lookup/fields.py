# SPDX-License-Identifier: Apache-2.0
"""Map existing assembler C object bodies to independent Rattle source and MIR."""
import argparse
import os
import re
import runpy
import struct
import subprocess
import tempfile
from pathlib import Path

from check import bodies, compile_mir, fingerprint, functions, here

ARM = here.parents[2]/"compiler/backend/arm64"
MACHINE = ARM/"assembler/src/machine.rt"
U32 = ("Ty", "Int", ("IntTy", "U32"))
I32 = ("Ty", "Int", ("IntTy", "I32"))
NAMES = {"rmif", "compare_lanes", "sign_lanes", "spread_lane"}
SYMBOLS = {"machine_rmif", "machine_cmeq_2d", "machine_sign_bits_2d", "machine_dup_2d"}


def machine(words, args):
    # Closed decoder for the observed Apple Clang register allocation.
    first, *inserts, low, high, combine, ret = words
    if (combine, ret) != (0x2a090100, 0xd65f03c0):
        raise ValueError("expected ORR W0,W8,W9 and RET")
    if low & 0xffe0001f != 0x52800009 or high & 0xffe0001f != 0x72a00009:
        raise ValueError("expected MOVZ/MOVK W9")
    value = {0x12000c28: args[1] & 15, 0x12001008: args[0] & 31}[first]
    for word in inserts:
        shift, src = {0x331b1008: (5, 0), 0x331b1028: (5, 1), 0x33101048: (16, 2)}[word]
        value = (value & ~(31 << shift)) | ((args[src] & 31) << shift)
    return value | ((low >> 5) & 65535) | (((high >> 5) & 65535) << 16)


def evaluate(fn, args, reg_id, reg_fn):
    if fn[3] != ("*Ty", *([U32] * len(args))) or fn[4] != U32:
        raise ValueError("expected u32 leaf")
    env = dict(enumerate(args))

    def get(op):
        if op[:2] == ("Operand", "Copy") and op[2][0] == "Local":
            return env[op[2][1]]
        if op[:2] == ("Operand", "Constant") and op[2] in (U32, I32) and op[3][0] == "u64":
            return op[3][1]
        raise ValueError(op)

    for s in fn[7][1:-1]:
        if s[:2] == ("Statement", "Call") and reg_fn and s[3] == (
                "FunctionRef", "Function", ("ItemId", reg_id), ("*GenericArg",)):
            _, arg = s[4]
            val = evaluate(reg_fn, [get(arg)], None, None)
        elif s[:2] == ("Statement", "Assign") and s[3][:2] == ("Rvalue", "Binary") and s[3][3] == U32:
            _, _, op, _, left, right = s[3]
            x, y = get(left), get(right)
            if op == ("BinaryOp", "BitOr"):
                val = x | y
            elif op == ("BinaryOp", "BitAnd") and right[1] == "Constant":
                val = x & y
            elif op == ("BinaryOp", "Shl", ("Mode", "Strict")) and right[1] == "Constant" and y < 32:
                val = (x << y) & 0xffffffff
            else:
                raise ValueError(op)
        else:
            raise ValueError(s)
        if s[2][0] != "Local" or s[2][1] in env:
            raise ValueError(s)
        env[s[2][1]] = val
    if fn[7][-1][:2] != ("Statement", "Return"):
        raise ValueError(fn[7][-1])
    return get(fn[7][-1][2])


def execute(work, reg, defs, checks, require_fold):
    # Run the extracted functions as separate leaves. Keep their bodies intact.
    src = work/"fields.rt"
    src.write_text(reg.decode() + "\n" + "\n".join(
        "#[inline(never)]\n" + body.decode().removeprefix("pub ") for _, body in defs.values()
    ) + "\nfn main() -> u8 {\n" + "\n".join(checks) + "\n42\n}\n")
    runtime = ARM.parent/"runtime/darwin"
    for mode, flags in [("baseline", ["--baseline"]), ("native", ["-O3", "--whole-program"])]:
        obj = work/(mode+".o")
        subprocess.run([os.environ["RATTLE_BIN"], "build", "--unproved", "--threads", "2",
                        "--target", "aarch64-macos", "--crate-name", "app", "--output", obj,
                        *flags, f"app={src}"], check=True)
        exe = work/mode
        subprocess.run(["cc", "-arch", "arm64", obj, runtime/"shim.c", runtime/"threads.c",
                        "-o", exe], check=True)
        if subprocess.run([exe], timeout=30).returncode != 42:
            raise ValueError(mode)
        print(mode, len(checks), "results matched the decoded reference")
        symbols = subprocess.check_output(["nm", "-n", obj], text=True)
        section = runpy.run_path(str(here.parent/"M7-writes/measure.py"))["section"]
        text = bytes(section(obj.read_bytes()))
        for name in sorted(NAMES):
            starts = re.findall(r"^([0-9a-f]+) [Tt] app::" + name + "$", symbols, re.M)
            start, = [int(s, 16) for s in starts if text.startswith(bytes.fromhex("fd7bbfa9"), int(s, 16))]
            end = text.index(bytes.fromhex("c0035fd6"), start, start+2048)+4
            words = [w for w, in struct.iter_unpack("<I", text[start:end])]
            count = sum(w & 0xffc00000 == 0x33000000 and (w >> 10 & 63) < (w >> 16 & 63)
                        for w in words)
            if require_fold and mode == "native":
                if name == "compare_lanes":
                    if count:
                        raise ValueError("three-input control was folded")
                else:
                    const = {"rmif": 0xba000400, "spread_lane": 0x4e080400,
                             "sign_lanes": 0x6f410400}[name]
                    low = 0x12000c28 if name == "rmif" else 0x12001008
                    insert = 0x331b1008 if name == "rmif" else 0x331b1028
                    tail = [low, insert, 0xd2800010 | (const & 65535) << 5,
                            0xf2a00010 | (const >> 16) << 5, 0x2a080200, 0x14000001,
                            0xaa0003e6, 0x910003bf, 0xa8c17bfd, 0xd65f03c0]
                    if words[7:] != tail or count != 1:
                        raise ValueError(("wrong field tail", name, list(map(hex, words[7:]))))
            print(name, len(words), "words through first RET,", count, "BFI")


def run(probe, work, native, require_fold=False):
    obj = work/"reference.o"
    subprocess.run(["clang", "-O3", "-arch", "arm64", "-c", ARM/"assembler/tests/ref/ref.c", "-o", obj], check=True)
    code = runpy.run_path(str(here.parent/"M7-writes/measure.py"))["section"](obj.read_bytes())
    syms = subprocess.check_output(["nm", "-n", obj], text=True)
    starts = [(int(a, 16), n) for a, n in re.findall(r"^([0-9a-fA-F]+) [Tt] _(\w+)$", syms, re.M)]
    sequences = {n: tuple(w for w, in struct.iter_unpack("<I", code[a:b]))
                 for (a, n), (b, _) in zip(starts, starts[1:]) if n in SYMBOLS}
    if sequences.keys() != SYMBOLS:
        raise ValueError(sequences.keys())
    source = MACHINE.read_bytes()
    pattern = rb"^(?:pub )?fn (\w+)\([^{}]+\{[^{}]+\}"
    defs = {m.start() + m[0].index(b"{"): (m[1].decode(), m[0])
            for m in re.finditer(pattern, source, re.M) if m[1].decode() in NAMES}
    keys = {defs[i][0]: fingerprint(rows) for i, rows, _ in bodies(probe, [MACHINE], True) if i in defs}
    reg, = [m[0] for m in re.finditer(pattern, (ARM/"encode/src/lib.rt").read_bytes(), re.M) if m[1] == b"reg"]
    compile_mir(work, b"\n".join([reg, *(src for _, src in defs.values())]))
    packed = {name.split("::")[-1]: (int.from_bytes(key, "little"), fn)
              for key, name, _, fn in functions(work/"source.mir")}
    if keys.keys() != NAMES or packed.keys() != NAMES | {"reg"}:
        raise ValueError("unexpected AST or MIR owners")
    # Zero and one-hot inputs distinguish the supported ORs of bits and constants.
    vectors = [[0]*3] + [[(1 << bit) if i == slot else 0 for i in range(3)]
                         for slot in range(3) for bit in range(32)]
    table = {tuple(machine(words, v) for v in vectors): n for n, words in sequences.items()}
    if len(table) != len(SYMBOLS):
        raise ValueError("ambiguous machine behavior")
    # Flip each immediate bit of MOVZ/MOVK. None may match a known leaf.
    for words in sequences.values():
        for index in (-4, -3):
            for bit in range(5, 21):
                mutated = list(words)
                mutated[index] ^= 1 << bit
                if tuple(machine(mutated, v) for v in vectors) in table:
                    raise ValueError(("undetected constant mutation", index, bit))
    hits = set()
    checks = []
    for name in sorted(keys):
        _, fn = packed[name]
        signature = tuple(evaluate(fn, v[:len(fn[3])-1], *packed["reg"]) for v in vectors)
        symbol = table[signature]
        hits.add(symbol)
        for v in vectors + [[0xffffffff]*3, [0xaaaaaaaa, 0x55555555, 31]]:
            params = ", ".join(map(str, v[:len(fn[3])-1]))
            expected = machine(sequences[symbol], v)
            checks.append(f"if {name}({params}) != {expected} {{ return {len(hits)}; }}")
        print(symbol, "->", name, keys[name], len(sequences[symbol])-5, "BFI")
        swapped = tuple(evaluate(fn, [v[1], v[0], v[2]][:len(fn[3])-1], *packed["reg"])
                        for v in vectors)
        if swapped in table:
            raise ValueError(("undetected operand swap", name))
    if hits != SYMBOLS:
        raise ValueError("expected a bijection")
    print("Rejected 128 changed immediates and four swapped argument mappings")

    if native or require_fold:
        execute(work, reg, defs, checks, require_fold)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("probe")
    parser.add_argument("--native", action="store_true")
    parser.add_argument("--require-fold", action="store_true",
                        help="check native execution and the entire adapted field packing tail")
    parser.add_argument("--work", type=Path, help="retain outputs in a new directory")
    args = parser.parse_args()
    if args.work:
        args.work.mkdir()
        run(args.probe, args.work, args.native, args.require_fold)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            run(args.probe, Path(tmp), args.native, args.require_fold)
