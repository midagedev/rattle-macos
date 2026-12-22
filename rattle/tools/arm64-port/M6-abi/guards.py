# SPDX-License-Identifier: Apache-2.0
"""Compile the two pure adapter guards alone and replay selected object words."""
import argparse
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"M6-native"))
from calls import section


def replay(path):
    text = bytes(section(path.read_bytes()))
    symbols = subprocess.check_output(["nm", "-n", path], text=True)
    entries = set(int(a, 16) for a in re.findall(r"^([a-fA-F0-9]+) [Tt] app::\w+$", symbols, re.M))
    quartets = set()
    selected = 0
    words = set()
    frames = set()
    for addr in entries:
        if not text.startswith(bytes.fromhex("fd7bbfa9 fd030091"), addr):
            continue
        end = text.find(bytes.fromhex("c0035fd6"), addr+28, addr+512)
        if end < addr + 44 or (end-addr) % 4:
            continue
        body = struct.unpack_from(f"<{(end-addr)//4}I", text, addr)
        if body[-3:] not in ((0xAA0003E6, 0x910003BF, 0xA8C17BFD),
                             (0x93407C06, 0x910003BF, 0xA8C17BFD)):
            continue
        frames.add(body[2])
        selected += 1
        # Preserve context for SIMD CountOnes, whose individual words
        # are deliberately rejected by the scalar data-word guard.
        index = 7
        while index < len(body)-3:
            w = body[index]
            if w & 0xfffffe1f in (0x1e270010, 0x9e670010):
                if index+4 > len(body)-3:
                    raise ValueError("truncated CountOnes quartet")
                quartets.add(body[index:index+4])
                index += 4
                continue
            if w >> 26 != 5 and w & 0xFE00001F != 0x34000010:
                words.add(w)
            index += 1
    if not selected:
        raise ValueError(f"no selected ARM64 functions in {path}")
    print(f"{path.name}: {selected} selected, {len(words)} unique data words")
    return words, frames, quartets


def assembled_shifts():
    # Use Apple's assembler as an independent positive oracle for all
    # 288 immediate shifts. LSL #0 and LSR #0 have identical encodings.
    lines = [f"{op} {reg}3, {reg}4, #{count}"
             for reg, width in (("w", 32), ("x", 64))
             for op in ("lsl", "lsr", "asr") for count in range(width)]
    with tempfile.TemporaryDirectory() as tmp:
        obj = Path(tmp)/"shifts.o"
        subprocess.run(["clang", "-arch", "arm64", "-x", "assembler", "-c", "-", "-o", obj],
                       input="\n".join(lines) + "\n", text=True, check=True)
        words = struct.unpack("<288I", section(obj.read_bytes()))
    if len(set(words)) != 286:
        raise ValueError("unexpected immediate shift aliases")
    return set(words)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("object", type=Path, nargs="*")
    args = parser.parse_args()
    source = (HERE/"adapter.rt").read_text()
    source = source[source.index("fn data_word("):source.index("// Keep the exact baseline")]
    # Both widths, scratch registers, compare with ZR, and special aliases.
    good = {0x92800010, 0xB2742FF0, 0xB2402FE0, 0xD2EFFFF1, 0xF29FFFF0, 0x93407C20, 0x53001C10, 0x5AC00800, 0xDAC00C00}
    for w in (0x0B010000, 0x4B100022, 0x1B117E03, 0x0A020001, 0x2A0003E0, 0x2A2103E0,
              0x4A110201, 0x1AC12002, 0x1AC12402, 0x1AC12802, 0x5AC01000, 0x5AC00000,
              0x6B1F001F, 0x6B01001F, 0x1A9F17E0, 0x1A9FD7EF, 0x117FFC01, 0x51000400):
        good.update((w, w | 0x80000000))
    bad = {0xB240FFE0, 0x32402FE0, 0xD2402FE0, 0x92402FE0, 0x10000000, 0x90000000, 0x910003FF, 0x910003E0, 0x8B130000, 0x9AC23000,
           0xFFFFFFFF, 0x6B010000, 0x1A9FF7E0, 0xF9400000, 0x94000001, 0xD61F0000}
    for r in range(18, 32):
        for w in (0x92800000, 0xB2742FE0, 0xAA0003E0, 0xD2800000, 0x91000000, 0x93407C00, 0x5AC00800, 0x1A9F17E0):
            bad.add(w | r)
    good.update(assembled_shifts())
    good.update((0x53001C83, 0x93407C83))  # UXTB W3,W4 and SXTW X3,W4
    # sf/N mismatch, illegal W counts, signed wrapping forms, unrelated
    # bitfield extracts, SP/ZR encodings and protected destinations.
    bad.update((0x53407C00, 0xD300FC00, 0x13407C00, 0x9300FC00,
                0x53207C00, 0x531F8000, 0x13010000, 0x93410000,
                0x53010800, 0xD3410800, 0xD340FFE0, 0xD340FFFD))
    good.update((0x0a210000, 0x8a210000, 0x331b1008, 0x331b1028))
    bad.update((0x0a210001, 0x8a220000, 0x0a210400, 0x8a210240,
                0x331b1009, 0x331b1048, 0x331b1408, 0x331a1008, 0xb35b1008))
    frames = {0xD10003A6, 0xD13FC3A6}
    quartets = set()
    for path in args.object:
        words, prefix, groups = replay(path)
        quartets.update(groups)
        good.update(words)
        frames.update(prefix)
    tests = [f"if !data_word({w}) {{ return 1; }}" for w in sorted(good)]
    tests += [f"if data_word({w}) {{ return 2; }}" for w in sorted(bad)]
    tests += [f"if !frame_word({w}) {{ return 3; }}" for w in sorted(frames)]
    for group in sorted(quartets):
        row = ", ".join(map(str, group))
        tests.append(f"    let group = [{row}, 0xd65f03c0u32];")
        tests.append("    for i in 0..4 { if count_slot(group[i]) != i+1 || !body_word(&group, i) { return 7; } }")
    tests.append("""    let mut k = 0u32;
    while k < 4096 {
        if frame_word(0xd10003a6 | (k << 10)) != (k % 16 == 0) { return 4; }
        k += 1;
    }""")
    # Sweep every combination of sf, N, signedness, immr and imms.
    # 286 unique shift aliases plus UXTB W and SXTW X are permitted.
    tests.append("""    let mut field = 0u32;
    let mut accepted = 0u32;
    while field < 32768 {
        let op = 0x13000083 | ((field & 8191) << 10) | ((field >> 13) << 30);
        if data_word(op) { accepted += 1; }
        field += 1;
    }
    if accepted != 288 { return 6; }""")
    tests += ["if frame_word(0xd14003a6) || frame_word(0xd10003bf) { return 5; }"]
    with tempfile.TemporaryDirectory() as tmp:
        rt = Path(tmp)/"probe.rt"
        rt.write_text("use arm64_encode::Size;\n" + source + "\nfn main() -> u8 {\n" + "\n".join(tests) + "\n42\n}\n")
        tree = HERE.parents[2]
        manifest = Path(tmp)/"probe.crates"
        deps = []
        for row in (HERE.parent/"M6-o3/crates").read_text().splitlines():
            name, path, *needs = row.split()
            if name in ("core", "std", "arm64_encode"):
                deps.append(" ".join([name, str((HERE.parent/"M6-o3"/path).resolve()), *needs]))
        manifest.write_text("\n".join([*deps, f"probe {rt} core std arm64_encode", ""]))
        exe = Path(tmp)/"run"
        subprocess.run(["bash", tree/"tools/rattle-mac/build.sh", manifest, "-o", exe], check=True)
        result = subprocess.run([exe], timeout=30)
        if result.returncode != 42:
            raise ValueError(f"guard test exited {result.returncode}")
    print(f"Accepted {len(good)} and rejected {len(bad)} words, checked all 4096 frame sizes and two malformed forms")


if __name__ == "__main__":
    main()
