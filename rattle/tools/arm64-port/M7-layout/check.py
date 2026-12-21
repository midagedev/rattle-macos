# SPDX-License-Identifier: Apache-2.0
"""Instantiate section bounds with a signed ARM64 Mach-O file."""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent


def facts(data):
    magic, cpu, _, kind, count, length = struct.unpack_from("<6I", data)
    if (magic, cpu, kind) != (0xfeedfacf, 0x100000c, 2) or 32 + length > len(data):
        raise ValueError("expected a thin arm64 executable")
    pos = 32
    backed, sections, segments = [], [], []
    for _ in range(count):
        cmd, width = struct.unpack_from("<II", data, pos)
        if width < 8 or width % 8 or pos + width > 32 + length:
            raise ValueError("invalid load command")
        if cmd == 0x19:  # LC_SEGMENT_64
            name, vm, span, file, size, _, _, n, flags = struct.unpack_from("<16s4Q4I", data, pos + 8)
            if width != 72 + 80*n or flags & 1:
                raise ValueError("unsupported segment layout")
            segments.append((vm, span, file, size))
            for index in range(n):
                label, owner, addr, length_s, off, _, _, _, attrs = struct.unpack_from(
                    "<16s16sQQ5I", data, pos + 72 + index*80)
                if owner != name:
                    raise ValueError("wrong section owner")
                sections.append((addr, length_s, vm, span))
                if attrs & 255 not in (1, 12, 18):  # zero-fill, GB zero-fill, TLS zero-fill
                    backed.append((file, size, vm, span, off, addr, length_s))
        pos += width
    if pos != 32 + length or not backed:
        raise ValueError("missing sections or bad command length")

    lines = []
    for i, (vm, span, file, size) in enumerate(segments):
        lines.append(f"pub segment-{i} : ({file} + {size} ≤ {len(data)}) × ({size} ≤ {span}) × ({vm} + {span} ≤ 2 ^ 64)\n"
                     f"segment-{i} = (omega, omega, omega)")
    for i, (a, n, vm, span) in enumerate(sections):
        lines.append(f"pub section-{i} : ({vm} ≤ {a}) × ({a} + {n} ≤ {vm} + {span})\n"
                     f"section-{i} = (omega, omega)")
    for i, fields in enumerate(backed):
        args = " ".join(map(str, fields))
        lines.append(f"pub mapped-{i} : Mapped {args}\nmapped-{i} = map-section {args} omega omega omega omega")
    for tag, intervals in [
        ("vm", [(v, s) for v, s, _, _ in segments]),
        ("file", [(f, b) for _, _, f, b in segments]),
        ("address", [(a, n) for a, n, _, _ in sections]),
        ("offset", [(o, n) for _, _, _, _, o, _, n in backed]),
    ]:
        ordered = sorted((a, n) for a, n in intervals if n)
        for i, ((a, n), (b, _)) in enumerate(zip(ordered, ordered[1:])):
            lines.append(f"pub {tag}-{i} : Separate {a} {n} {b}\n{tag}-{i} = disjoint {a} {n} {b} omega")
    print(f"{len(segments)} segments, {len(sections)} sections, {len(backed)} file-backed", flush=True)
    return "\n\n".join(lines)


with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    if len(sys.argv) > 2:
        raise SystemExit("usage: check.py [signed executable]")
    if len(sys.argv) == 2:
        exe = Path(sys.argv[1]).resolve()
    else:
        exe = folder / "p"
        subprocess.run(["clang", "-arch", "arm64", "-x", "c", "-", "-o", exe], check=True,
                       input=b"int x=42; int y[3000]; int main(void){return x+y[1];}")
    subprocess.run(["codesign", "-v", exe], check=True)
    steps = here.parent / "M7-steps"
    config = json.loads((steps / "antt-project.json").read_text())
    config["name"] = "ImageLayout"
    config["mounts"] = {k: str((steps/v).resolve()) for k, v in config["mounts"].items()}
    (folder/"antt-project.json").write_text(json.dumps(config))
    src = folder/"src"
    src.mkdir()
    path = src/"Lib.antt"
    body = (here/"Lib.antt").read_text() + "\n" + facts(exe.read_bytes()) + "\n"
    path.write_text(body)
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", src]
    subprocess.run(cmd, check=True)
    for old, new, claim in [
        ("(pos - file)", "(pos - file) + 1", "map-section"),
        ("off + size ≤ file + bytes →", "off + size ≤ file + bytes + 1 →", "map-section"),
        ("left + size ≤ right →", "left + size ≤ right + 1 →", "disjoint"),
    ]:
        if body.count(old) != 1:
            raise ValueError(old)
        path.write_text(body.replace(old, new))
        bad = subprocess.run(cmd, capture_output=True, text=True)
        if bad.returncode != 1 or f"in `{claim}`" not in bad.stdout + bad.stderr:
            raise ValueError((bad.stdout + bad.stderr)[:700])
        print("Rejected", new, flush=True)
