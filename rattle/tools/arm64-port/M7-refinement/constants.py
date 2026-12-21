# SPDX-License-Identifier: Apache-2.0
"""Exhaustive logical masks and sampled wide moves through MovAbs."""
import ctypes
import itertools
import platform
import subprocess

ALL = (1 << 64) - 1
SIZES = (2, 4, 8, 16, 32, 64)


def masks():
    result = {}
    for size in SIZES:
        for count in range(1, size):
            for rot in range(size):
                bits = sum(1 << ((i-rot) % size) for i in range(count))
                value = sum(bits << j for j in range(0, 64, size))
                field = ((size == 64) << 12) | (rot << 6) | ((-2*size & 63) + count-1)
                result[value] = (field, size)
    if len(result) != 5334:
        raise ValueError("incomplete logical mask set")
    return result


def wide(code, value, dest):
    # Validate the instruction class before executing any emitted words.
    if len(code) not in range(1, 5):
        raise ValueError(code)
    expr = None
    for i, w in enumerate(code):
        op = w >> 23
        lane = (w >> 21) & 3
        part = (w >> 5) & 65535
        if (w & 31) != dest:
            raise ValueError(code)
        if i == 0 and op in (0x92800000 >> 23, 0xD2800000 >> 23):
            actual = part << (16*lane)
            if op == 0x92800000 >> 23:
                actual ^= ALL
            expr = f"(initial {w} (λ j. 0) {dest})"
        elif i and op == 0xF2800000 >> 23:
            actual = (actual & ~(65535 << (16*lane))) | (part << (16*lane))
            expr = f"(patch {expr} ({w} / 2097152 % 4) ({w} / 32 % 65536))"
        else:
            raise ValueError(code)
    if actual != value:
        raise ValueError((code, value))
    return expr


def compare_selection(value, line, logical):
    raw, recognized, emitted = line.split("|")
    plan = list(map(int, raw.split()))
    field = logical[value][0] if value in logical else 0xFFFFFFFF
    if int(recognized) != field:
        raise ValueError(("logical immediate", value, field, recognized))
    halves = [(value >> i) & 65535 for i in (0, 16, 32, 48)]
    inv = halves.count(65535) > halves.count(0)
    skip = 65535 if inv else 0
    changed = [(i, v) for i, v in enumerate(halves) if v != skip] or [(0, skip)]
    expected = []
    for i, v in changed:
        base = 0x92800000 if inv else 0xD2800000
        if expected:
            base = 0xF2800000
        elif inv:
            v ^= 65535
        expected.append(base | (i << 21) | (v << 5))
    if plan != expected:
        raise ValueError(("wide_moves", value, expected, plan))
    code = list(map(int, emitted.split()))
    if len(plan) > 1 and value in logical:
        expected = [0xB20003E0 | (field << 10)]
    if code != expected:
        raise ValueError(("materialize", value, code, expected))
    shape = tuple(v if v in (0, 65535) else 1 for v in halves)
    return code, shape, plan


def run(tmp, model):
    logical = masks()
    values = dict.fromkeys(logical)
    for halves in itertools.product((0, 65535, 0x1234, 0x89AB), repeat=4):
        values[sum(h << (16*i) for i, h in enumerate(halves))] = None
    argv = "".join(f"{v}\n" for v in values)
    rows = subprocess.check_output([tmp / "emit", "absolute"], input=argv, text=True).splitlines()
    if len(rows) != len(values):
        raise ValueError("unexpected MovAbs output count")
    examples = {}
    shapes = {}
    assembly = [".text", ".globl _probe", "_probe:"]
    count = 0
    # Rdi maps to X0. Only MOV-wide or ORR-immediate X0,XZR are allowed.
    for value, line in zip(values, rows):
        code, shape, plan = compare_selection(value, line, logical)
        shapes.setdefault(shape, (value, plan, code))
        if len(code) == 1 and code[0] >> 23 == 0xB2000000 >> 23:
            field, size = logical[value]
            if code != [0xB20003E0 | (field << 10)]:
                raise ValueError((value, code))
            count += 1
            examples.setdefault(("orr", size), (value, f"(logical {code[0]})"))
        else:
            expr = wide(code, value, 0)
            examples.setdefault((code[0] >> 23, len(code)), (value, expr))
        assembly.extend(f".long {word}" for word in code)
        assembly += ["ret", ".balign 32"]
    if {key[1] for key in examples if key[0] == "orr"} != set(SIZES):
        raise ValueError("missing ORR element sizes")
    if platform.system() == "Darwin" and platform.machine() == "arm64":
        (tmp / "constants.s").write_text("\n".join(assembly)+"\n")
        subprocess.run(["clang", "-arch", "arm64", "-dynamiclib", "constants.s",
                        "-o", "constants.dylib"], cwd=tmp, check=True)
        lib = ctypes.CDLL(str(tmp / "constants.dylib"))
        addr = ctypes.cast(lib.probe, ctypes.c_void_p).value
        call = ctypes.CFUNCTYPE(ctypes.c_uint64)
        for i, value in enumerate(values):
            if call(addr+32*i)() != value:
                raise ValueError(f"native MovAbs {value}")
        print(f"Ran {len(values)} native MovAbs cases with {count} ORR instructions", flush=True)
    else:
        print("Native MovAbs execution skipped outside Apple Silicon macOS", flush=True)
    if len(shapes) != 81:
        raise ValueError("incomplete halfword classes")
    for i, (v, plan, code) in enumerate(shapes.values()):
        inv = str(plan[0] >> 23 == 0x92800000 >> 23).lower()
        use_mask = str(v in logical and len(plan) > 1).lower()
        model += f"""
pub plan-{i} : (inverted {v} ≡ {inv}) × (cost {inv} {v} ≡ {len(plan)})
    × (selected {v} {use_mask} {code[0]} ≡ {v})
plan-{i} = (refl, refl, refl)
"""
    for i, (v, expr) in enumerate(examples.values()):
        model += f"""
pub actual-{i} : Refines (MovAbs Rdi {v}) (put (home Rdi) {expr})
actual-{i} = absolute Rdi _ {v} refl
"""
    # Same proof for the five smaller element widths, varying N:imms.
    template = model[model.index("pub logical-64"):].split("\n\n")[0]
    for size in SIZES[:-1]:
        base = 0xB20003E0 + ((-2*size & 63) << 10)
        model += "\n" + template.replace("64", str(size)).replace("0xB24003E0", hex(base)) + "\n"
    return model
