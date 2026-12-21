# SPDX-License-Identifier: Apache-2.0
"""Run the Mid selector's ARM64 object through both Mach-O linkers."""
import os
from pathlib import Path
import shutil
import re
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
build = here.parents[1] / "rattle-mac/build.sh"
sys.path.insert(0, str(here.parent / "M7-writes"))
from measure import section
sys.path.insert(0, str(here.parent / "M7-mir-step"))
from boundary import read_crate
sys.path.insert(0, str(here.parent / "M6-patch"))
from leaf_patch import compile_mir, patch


def manifest(root):
    # Reuse a bootstrapped table or reproduce just that generated crate
    # using bootstrap/steps.sh's generate_sources expression in our temp dir.
    tree = here.parents[2]
    rows = []
    for row in (here / "crates").read_text().splitlines():
        name, file, *deps = row.split()
        path = (here / file).resolve()
        if name == "table_listings" and not path.is_file():
            antt = os.environ.get("ANTT", tree / "build/cargo-mac/release/antt")
            tables = tree / "compiler/backend/abi/tables"
            body = subprocess.check_output([antt, "nf", "--whole", "--no-cache",
                tables / "assembly/src/Print.antt", "text"], cwd=tree)
            path = root / "listings" / "lib.rt"
            path.parent.mkdir()
            path.write_bytes((tables / "listings/line.rt").read_bytes() + body.replace(b'"', b''))
        rows.append(" ".join([name, str(path), *deps]))
    output = root / "probe.crates"
    output.write_text("\n".join(rows) + "\n")
    return output


def source_mir(root, source, data, changed_only=False):
    written = []
    version, = re.findall(rb"^rattle ([a-f0-9]{16}) mir\n", data)
    # This fixture has empty versions. The four-byte limits field starts
    # at byte 46. read_crate checks the three envelope checksums.
    items = read_crate(data, version, data[46:50])
    expected = set(re.findall(rb"pub fn (\w+)\(", source.read_bytes()))
    for key, (kind, name, body) in items.items():
        leaf = name.removeprefix(b"source::")
        if kind != "function" or not name.startswith(b"source::") or leaf not in expected:
            raise ValueError(f"unexpected source MIR {name!r}")
        expected.remove(leaf)
        path = root / (leaf.decode("ascii") + ".packed")
        payload = key + struct.pack("<I", len(body)) + body
        if changed_only and path.read_bytes() == payload:
            continue
        path.write_bytes(payload)
        written.append(leaf)
    if expected:
        raise ValueError(f"missing source MIR {expected}")
    if changed_only and written != [b"combine"]:
        raise ValueError(f"unexpected changed MIR files {written}")


def control(i, ins):
    sites = [j for j, w in enumerate(ins) if w & 0xff00001f == 0x35000010]
    returns = [j for j, w in enumerate(ins) if w == 0xd65f03c0]
    if len(sites) != (2 if i in (68, 69) else 1):
        raise ValueError(f"wrong CBNZ count for leaf {i}")
    for site in sites:
        target = site + ((ins[site] >> 5) & 0x7ffff)
        if not (site + 1 < target < len(ins) and target - 1 in returns):
            raise ValueError(f"invalid forward CBNZ target for leaf {i}")
    if i < 70:
        if len(returns) != len(sites) + 1 or returns[-1] != len(ins) - 1:
            raise ValueError(f"missing return for leaf {i}")
        return
    back = ins[-1]
    target = len(ins) - 1 + (back & 0x3ffffff) - (1 << 26)
    if (back >> 26 != 5 or target != (0 if i == 70 else 2)
            or sites[0] != target + 4 or len(returns) != 1):
        raise ValueError(f"invalid countdown edge for leaf {i}")
    # A one-word error would skip the comparison on the next iteration.
    if ins[target] != (0xeb1f003f if i == 70 else 0x6b1f003f):
        raise ValueError(f"wrong countdown comparison for leaf {i}")


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    host = root / "host"
    subprocess.run(["bash", build, manifest(root), "-o", host], check=True)
    lengths = [2, 4] * 18 + [6, 4, 6, 4, 6, 4, 6, 4, 9, 7]
    lengths += [4, 4, 4, 7, 4, 4, 11, 4, 4]  # source u64
    lengths += [6, 6, 6, 7, 7, 7, 13, 6, 6]  # source u32
    lengths += [11, 13, 13, 17]  # minimum, gap64, maximum, gap32
    lengths += [20, 22, 14, 17]  # nested decisions and countdown loops
    literals = [0, 7, 4095, 4096, 4097, 0xfff000, 0x1000000]
    patterns = [(width, sub, left, n) for width in (32, 64) for sub in (False, True)
                for left in (False, True) for n in literals]
    immediate_words = []
    for width, sub, left, n in patterns:
        direct = not (sub and left) and n not in (4097, 0x1000000)
        lengths.append(2 if direct else 3)
        field = n if n < 4096 else 4096 + n // 4096
        base = (0x91000000 if width == 64 else 0x11000000) | (int(sub) << 30)
        immediate_words.append(base | (field << 10) if direct else None)
    shift_words = []
    for width in (32, 64):
        for kind in ("lsl", "lsr", "asr"):
            for count in (0, 1, 31, 32, 33, 63, 64, 65):
                k = count % width
                r, top = ((-k) % width, width-1-k) if kind == "lsl" else (k, width-1)
                base = 0x13000000 if kind == "asr" else 0x53000000
                shift_words.append(base | (0x80400000 if width == 64 else 0) | r << 16 | top << 10)
                lengths.append(2)
    masks = [0, 0xff, 0x1000, 0x55555555, 0x80000001, 0x1234, 0xffffffff, 0x8000000000000001]
    logical = []
    assembly = []
    for width in (32, 64):
        reg = "w0" if width == 32 else "x0"
        for op in ("and", "orr", "eor"):
            for left in (False, True):
                for j, bits in enumerate(masks):
                    direct = j in ((1, 2, 3, 4) if width == 32 else (1, 2, 6, 7))
                    logical.append(len(assembly) if direct else None)
                    if direct:
                        assembly.append(f"{op} {reg}, {reg}, #{bits}")
                    lengths.append(2 if direct else 3 + int(width == 64 and j in (3, 4)))
    subprocess.run(["clang", "-arch", "arm64", "-c", "-x", "assembler", "-", "-o", "logic.o"],
                   input="\n".join(assembly)+"\n", text=True, cwd=root, check=True)
    logic_bytes = section((root / "logic.o").read_bytes())
    names = [f"leaf{i}" for i in range(len(lengths))]
    declarations, calls = [], []
    for i, name in enumerate(names):
        if i < 55 or i in (64, 65, 68, 70) or i >= 72:
            declarations.append(f"extern U {name}(U, U);")
            calls.append(name)
            continue
        declarations.append(f"extern uint32_t {name}(uint32_t, uint32_t);")
        declarations.append(f"static U call_{name}(U x, U y) {{ return {name}(x, y); }}")
        calls.append(f"call_{name}")
    (root / "leaves.h").write_text("\n".join(declarations) +
        "\nstatic U (*const leaves[])(U,U) = {" + ",".join(calls) + "};\n")
    subprocess.run(["clang", "-Wall", "-Werror", "-arch", "arm64", "-I.", "-c",
                    here / "oracle.c", "-o", "oracle.o"], cwd=root, check=True)
    # Deliberately change only the input to MIR lowering. Keep the host
    # reference and the C oracle unchanged, and require a failing leaf.
    original = here / "source.rt"
    changed = root / "changed.rt"
    changed.write_text(original.read_text().replace("x ^ y", "x | y", 1))
    lookup = here.parent / "M6-lookup/source.rt"
    leaves = root / "leaves.rt"
    leaves.write_bytes(lookup.read_bytes() + b"""
pub fn changed32(x: u32, y: u32) -> u32 { x & (x ^ y) }
pub fn swapped_bic(x: u64, y: u64) -> u64 { y & (x ^ y) }
""")
    source_mir(root, leaves, compile_mir(root, leaves.read_bytes()))
    original_image = compile_mir(root, original.read_bytes())
    source_mir(root, original, original_image)
    updated, count = patch(root, original.read_bytes(), changed.read_bytes(), original_image)
    if count != 1 or updated != compile_mir(root, changed.read_bytes()):
        raise ValueError("patched XOR to OR differs from a full MIR rebuild")
    source_mir(root, changed, updated, changed_only=True)
    subprocess.run([host], cwd=root, stdout=subprocess.DEVNULL, check=True)
    mutant = root / "mutant"
    (root / "self-linked").rename(mutant)
    mutant.chmod(0o755)
    restored, count = patch(root, changed.read_bytes(), original.read_bytes(), updated)
    if count != 1 or restored != original_image:
        raise ValueError("MIR rollback differs from original")
    source_mir(root, original, restored, changed_only=True)
    print("Patched and restored combine.packed, retained 29 other MIR bodies")
    listing = subprocess.check_output([host], cwd=root, text=True).splitlines()
    sizes = [len(row.split()) - 1 for row in listing if row.startswith("words ")]
    if sizes != lengths:
        raise ValueError(f"unexpected instruction counts {list(enumerate(sizes[46:72], 46))}")
    lines = iter(listing)
    obj = root / "leaves.o"
    code = section(obj.read_bytes())
    symbols = subprocess.check_output(["nm", "-gU", obj], text=True)
    offsets = {name: int(addr, 16) for addr, name in
               re.findall(r"^([0-9a-fA-F]+) T _(\w+)$", symbols, re.M)}
    if set(offsets) != set(names) | {"main"}:
        raise ValueError(f"unexpected exported text symbols {symbols}")
    reloc = subprocess.check_output(["otool", "-rv", obj], text=True)
    sites = re.findall(r"^([0-9a-fA-F]+)\s+True\s+long\s+True\s+BR26\s+False\s+_run_checks$",
                       reloc, re.M)
    if [int(site, 16) for site in sites] != [offsets["main"]] or struct.unpack_from(
            "<I", code, offsets["main"]) != (0x14000000,):
        raise ValueError(f"missing entry tail branch to C oracle {reloc}")
    cases = []
    for i, length in enumerate(lengths):
        tag, *words = next(lines).split()
        expected = struct.pack(f"<{length}I", *map(int, words))
        at = offsets[names[i]]
        if tag != "words" or code[at:at + len(expected)] != expected:
            raise ValueError(f"unexpected leaf {i}")
        if i >= 176:
            slot = logical[i-176]
            if slot is not None and expected != bytes(logic_bytes[4*slot:4*slot+4]) + struct.pack("<I", 0xd65f03c0):
                raise ValueError(f"wrong logical immediate in leaf {i}")
        elif i >= 128:
            if struct.unpack("<II", expected) != (shift_words[i-128], 0xD65F03C0):
                raise ValueError(f"bad immediate shift in leaf {i}")
        elif i >= 72:
            first, = struct.unpack_from("<I", expected)
            width, sub, left, _ = patterns[i - 72]
            direct = immediate_words[i - 72]
            if direct is not None and first != direct:
                raise ValueError((patterns[i - 72], hex(first), hex(direct)))
            if direct is None:
                # Materialize in X16. Subtracting a register from a constant
                # requires the opposite source fields, even for a tiny constant.
                tail = 0x8B000000 if width == 64 else 0x0B000000
                if sub:
                    tail |= 1 << 30
                tail |= (16 << 5) if left else (16 << 16)
                if struct.unpack_from("<II", expected, len(expected)-8) != (tail, 0xD65F03C0):
                    raise ValueError(f"bad fallback registers for {patterns[i - 72]}")
        elif i >= 64:
            control(i, struct.unpack(f"<{length}I", expected))
        if 36 <= i < 46 and i % 2:
            op = ["Mul64", "Add32", "Shl64", "Sar32", "Xor64"][(i - 36) // 2]
            print(f"{op} before {lengths[i - 1]} words, folded {length} words")
        for _ in range(100):
            x, y, z = map(int, next(lines).split())
            cases.append(f"{i} {x} {y} {z}\n")
    if next(lines, None) is not None:
        raise ValueError("unexpected extra output")
    subprocess.run(["clang", "-arch", "arm64", obj, "oracle.o", "-o", "native"],
                   cwd=root, check=True)
    (root / "self-linked").chmod(0o755)
    for exe in ("native", "self-linked"):
        subprocess.run(["codesign", "--verify", root / exe], check=True)
        subprocess.run([root / exe], input="".join(cases), text=True, timeout=30, check=True)
        print(f"{exe} passed {len(names)} Mach-O leaves, {len(cases)} baseline comparisons")
    mismatch = subprocess.run([mutant], input="".join(cases), text=True, timeout=30, capture_output=True)
    if mismatch.returncode != 1 or mismatch.stderr.strip() != (
            "leaf 46 (1,1) got 1 baseline 0 reference 0"):
        raise ValueError(f"unexpected source mutation verdict {mismatch}")
    print("Rejected source XOR to OR mutation and 28 Mid plus 4 source cases")
    # Force the forbidden 7 - x -> x - 7 rewrite in the actual W leaf.
    index = 72 + patterns.index((32, True, True, 7))
    at = offsets[names[index]]
    altered = bytearray(obj.read_bytes())
    struct.pack_into("<I", section(altered), at + 4, 0x4B100000)
    (root / "swapped.o").write_bytes(altered)
    subprocess.run(["clang", "-arch", "arm64", "swapped.o", "oracle.o", "-o", "swapped"],
                   cwd=root, check=True)
    wrong = subprocess.run([root / "swapped"], input="".join(cases), text=True,
                           capture_output=True, timeout=30)
    if wrong.returncode != 1 or wrong.stderr.strip() != (
            f"leaf {index} (0,7) got 4294967289 baseline 7 reference 7"):
        raise ValueError(f"unexpected swapped subtraction verdict {wrong}")
    print("Rejected swapped operands for 7 - x")
    if path := os.environ.get("M6_O3_OBJECT"):
        shutil.copyfile(obj, path)
