# SPDX-License-Identifier: Apache-2.0
"""Prove equality on actual app::six ARM64 object code before and after coalescing."""
import argparse
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile

here = Path(__file__).resolve().parent


def words(path):
    data = path.read_bytes()
    magic, arch, _, kind, count = struct.unpack_from("<5I", data)
    if (magic, arch, kind) != (0xFEEDFACF, 0x100000C, 1):
        raise ValueError("expected thin ARM64 MH_OBJECT")
    pos = 32
    sections = []
    for _ in range(count):
        cmd, size = struct.unpack_from("<II", data, pos)
        if cmd == 25:
            n, = struct.unpack_from("<I", data, pos+64)
            for i in range(n):
                name, seg, start, length, file, _, reloc, nr = struct.unpack_from(
                    "<16s16sQQ4I", data, pos+72+i*80)
                if (name.rstrip(b"\0"), seg.rstrip(b"\0")) == (b"__text", b"__TEXT"):
                    sections.append((start, length, file, reloc, nr))
        pos += size
    (start, length, file, reloc, nr), = sections
    symbols = subprocess.check_output(["nm", str(path)], text=True, timeout=30)
    sites = re.findall(r"^([0-9a-fA-F]+) [Tt] app::six$", symbols, re.M)
    # Some versions emit a signature symbol with the same spelling.
    offsets = [int(site, 16) - start for site in sites]
    offset, = [i for i in offsets if 0 <= i < length and
               data[file+i:file+i+4] == bytes.fromhex("fd7bbfa9")]
    if offset < 0 or offset % 4 or offset >= length or file + length > len(data):
        raise ValueError("bad text symbol")
    found = []
    for i in range(offset, min(length, offset + 128), 4):
        w, = struct.unpack_from("<I", data, file+i)
        found.append(w)
        if w == 0xD65F03C0:
            break
    for i in range(nr):
        place, = struct.unpack_from("<I", data, reloc+i*8)
        if offset <= place < offset + 4*len(found) and place != offset + 20:
            raise ValueError("unexpected relocation inside six")
    return found


def parts(code):
    if code[:5] != [0xA9BF7BFD, 0x910003FD, 0xD101C3A6, 0xEB1B00DF, 0x5400004A]:
        raise ValueError("unexpected prologue")
    if code[5] >> 26 != 5 or code[6] != 0x910000DF:
        raise ValueError("unexpected stack check")
    if code[-5] != 0x14000001 or code[-3:] != [0x910003BF, 0xA8C17BFD, 0xD65F03C0]:
        raise ValueError("unexpected exit")
    return code[7:-5], code[-4]


def block(name, code):
    body, exit_word = parts(code)
    values = ", ".join(f"0x{word:08X}" for word in body)
    return f"""abbrev pub {name} : List ℕ
{name} = [ {values} ]

abbrev pub {name}-exit : ℕ
{name}-exit = 0x{exit_word:08X}

pub {name}-valid : (valid-all {name} ≡ true) × ({name}-exit ≡ 0xAA0003E6)
{name}-valid = (refl, refl)
"""


def check(root, old, new, expected=None):
    fixture = '("six", "x: u64, y: u64, z: u64, a: u64, b: u64, c: u64", "u64", "((x | y) & (z ^ a)) ^ (b | c)", True)'
    if fixture not in (here.parent/"M6-native/oracle.py").read_text():
        raise ValueError("review changed six argument fixture")
    removed = len(old) - len(new)
    if len(old) != 23 or removed not in range(6):
        raise ValueError("expected the original six and at most five removed copies")
    if expected is not None and removed != expected:
        raise ValueError(f"expected {expected} removed words, got {removed}")

    def sites(code):
        # Only optional intermediates are X-register MOV aliases.
        indices = [i for i in range(7, len(code)-5) if code[i] & 0xFFE0FFE0 != 0xAA0003E0]
        if len(indices) != 5:
            raise ValueError("expected five arithmetic words")
        return indices

    sites(old)
    first, second, third, fourth, fifth = sites(new)
    project = json.loads((here/"antt-project.json").read_text())
    project["mounts"] = {k: str((here/v).resolve()) for k, v in project["mounts"].items()}
    (root/"antt-project.json").write_text(json.dumps(project))
    src = (root/"src/Lib.antt")
    src.parent.mkdir()
    template = (here/"six.antt").read_text()

    def source(a, b):
        return template.replace("-- OBJECT WORDS", block("before", a) + "\n" + block("after", b))

    cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-advice", "src/Lib.antt"]
    src.write_text(source(old, new))
    subprocess.run(cmd + ["--no-cache"], cwd=root, timeout=120, check=True)
    for code, i, mask, target in [
        (old, 8, 1 << 16, "before-result"),
        (new, first, 1, "after-result"),
        (new, second, 1 << 5, "after-result"),
        (new, third, 1 << 29, "after-result"),
        (new, fourth, 1 << 16, "after-result"),
        (new, fifth, 1 << 31, "after-valid"),
        (new, first, 1 << 10, "after-valid"),
        (new, -4, 1, "after-valid"),
    ]:
        bad = code.copy()
        bad[i] ^= mask
        src.write_text(source(bad, new) if code is old else source(old, bad))
        proc = subprocess.run(cmd, cwd=root, text=True, capture_output=True, timeout=120)
        output = proc.stdout + proc.stderr
        if proc.returncode != 1 or f"in `{target}`" not in output:
            raise ValueError((target, output[:500]))
        print("Rejected", target, i)
    for i in (2, 4, -5, -2):
        bad = new.copy()
        bad[i] ^= 1
        try:
            parts(bad)
        except ValueError:
            continue
        raise ValueError("missed frame mutation")
    print(f"app::six {len(old)} to {len(new)} words ({removed} removed), X6 proved. Four frame mutations rejected.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--removed", type=int, choices=range(6), help="require this exact reduction in words")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), words(args.before), words(args.after), args.removed)
