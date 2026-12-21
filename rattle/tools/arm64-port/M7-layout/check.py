# SPDX-License-Identifier: Apache-2.0
"""Instantiate section bounds with a signed ARM64 Mach-O file."""
import json
import os
import re
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent


def trace_words(exe):
    # Match the instruction layout in M7-compose, independently of file offsets.
    symbols = subprocess.check_output(["nm", exe], text=True)
    if "mylib::next.thunk" not in symbols:
        return {}, None
    model = (here.parent/"M7-compose/Trace.antt").read_text()
    fields = {k: int(v, 16) for k, v in re.findall(r"^([a-z-]+) = (0x[0-9A-F]+)$", model, re.M)}
    def words(text):
        return [int(v, 16) for v in re.findall(r"some (0x[0-9A-F]{8})", text)]
    frame = words(model.split("pub frame-words :")[1])
    outer = words(model.split("pub outer-words :")[1].split("pub frame-words :")[0])
    inner = words((here.parent/"M7-mir-step/Lib.antt").read_text().split("pub sequence :")[1])
    if (len(frame), len(outer), len(inner)) != (9, 2, 7):
        raise ValueError("review trace layout")
    callee = frame[:5] + [fields["jump"]] + frame[5:6] + inner + frame[6:]
    caller = (frame[:2] + outer[:1] + frame[3:5] + outer[1:] + frame[5:6]
              + [fields["literal"], fields["bl"]] + inner[1:4] + frame[6:])
    expected = {}
    for name, pc, sequence in [("app::main.thunk", fields["call-pc"] - 32, caller),
                               ("mylib::next.thunk", fields["entry"], callee),
                               ("_overflow", fields["handler"], [fields["trap-word"]])]:
        address, = re.findall(r"^([0-9a-f]+) [tT] " + re.escape(name) + "$", symbols, re.M)
        if int(address, 16) != pc:
            raise ValueError(name)
        expected.update((pc + 4*i, w) for i, w in enumerate(sequence))
    if len(expected) != 33:
        raise ValueError("overlapping trace")
    return expected, fields


def fetches(data, expected, idx, fields, trace):
    file, _, vm, span, off, addr, size = fields
    if not expected:
        expected = {addr: struct.unpack_from("<I", data, off)[0]}
    entries, lines = [], []
    for j, (pc, word) in enumerate(sorted(expected.items())):
        i = pc - addr
        if pc % 4 or i < 0 or i+4 > size or off+i+4 > len(data):
            raise ValueError("instruction outside __text")
        for k in range(off+i, off+i+4):
            entries.append(f"cond (eqb pos {k}) {data[k]} (")
        args = " ".join(map(str, fields))
        lines.append(f"pub fetch-{j} : (slide : ℕ) → {vm} + {span} + slide ≤ 2 ^ 64 → "
                     f"little (loaded image {file} {vm} slide) ({pc} + slide) ≡ {word}\n"
                     f"fetch-{j} slide fits =\n"
                     f"    let at-pc : {pc} + slide ≡ {addr} + slide + {i} = omega in\n"
                     f"    rw at-pc (fetch-at image {args} {i} {word} mapped-{idx} omega refl slide fits)")
    print(f"Instruction fetch count: {len(expected)}", flush=True)
    image = "abbrev pub image : Bytes\nimage pos = " + "".join(entries) + "0" + ")"*len(entries)
    if trace:
        ret_pc, cont = trace["entry"] + 64, trace["call-pc"] + 4
        values = {"RETPC": ret_pc, "CONT": cont, "NEXTWORD": expected[cont],
                  "RETINDEX": sorted(expected).index(ret_pc),
                  "NEXTINDEX": sorted(expected).index(cont),
                  "CALL": trace["call-pc"], "ENTRY": trace["entry"], "VM": vm,
                  "SPAN": span, "FILE": file, "WORD": trace["bl"],
                  "INDEX": sorted(expected).index(trace["call-pc"])}
        lines.append(re.sub(r"@([A-Z]+)", lambda hit: str(values[hit[1]]),
                            (here/"Call.antt.in").read_text()))
    return [image, *lines]


def facts(data, expected, trace):
    magic, cpu, _, kind, count, length = struct.unpack_from("<6I", data)
    if (magic, cpu, kind) != (0xfeedfacf, 0x100000c, 2) or 32 + length > len(data):
        raise ValueError("expected a thin arm64 executable")
    pos = 32
    backed, sections, segments, text = [], [], [], []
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
                    if name.rstrip(b"\0") == b"__TEXT" and label.rstrip(b"\0") == b"__text":
                        text.append(len(backed))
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
    idx, = text
    lines.extend(fetches(data, expected, idx, backed[idx], trace))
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
    expected, trace = trace_words(exe)
    imports = ""
    extra = []
    if trace:
        config["mounts"]["A64Steps"] = str(steps)
        imports = ("from A64Steps use State, at, execute, target26, resume\n"
                   "from std.Option use some\nfrom Prim.Native.Nat use ◌%◌\n")
        extra = [
            ("(s.pc + 4))", "(s.pc + 8))", "fetched-call"),
            (f"some (at s ({trace['entry']} + slide)", f"some (at s ({trace['entry'] + 4} + slide)", "fetched-call"),
            ("last.lr ≡ entered.lr", "last.lr ≡ entered.lr + 4", "fetched-return"),
            ("resume last (little mem last.pc)", "resume last (little mem (last.pc + 4))", "fetched-return"),
            ("little mem out.pc", "little mem (out.pc + 4)", "fetched-return"),
        ]
    (folder/"antt-project.json").write_text(json.dumps(config))
    src = folder/"src"
    src.mkdir()
    path = src/"Lib.antt"
    body = imports + (here/"Lib.antt").read_text() + "\n" + facts(exe.read_bytes(), expected, trace) + "\n"
    path.write_text(body)
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", src]
    subprocess.run(cmd, check=True)
    first = re.search(r"image pos = cond \(eqb pos [0-9]+\) ([0-9]+) ", body)
    corrupt = first[0][:first.start(1)-first.start()] + str(int(first[1]) ^ 1) + " "
    for old, new, claim in [
        *extra,
        (first[0], corrupt, "fetch-0"),
        ("pc - (vm + slide)", "pc - vm", "fetch-at"),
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
