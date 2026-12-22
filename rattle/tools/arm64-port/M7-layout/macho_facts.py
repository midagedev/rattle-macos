# SPDX-License-Identifier: Apache-2.0
"""Generate AnTT declarations for section bounds and mapped words."""
from pathlib import Path
import re
import struct
import subprocess

here = Path(__file__).resolve().parent


def trace_words(exe, locations=None):
    # Match the instruction layout in M7-compose, independently of file offsets.
    if locations is None:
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
        if locations is None:
            address, = re.findall(r"^([0-9a-f]+) [tT] " + re.escape(name) + "$", symbols, re.M)
            actual = int(address, 16)
        else:
            actual = locations[name][0]
        if actual != pc:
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
    reader = (f"abbrev pub text-end : ℕ\ntext-end = {vm} + {span}\n\n"
              f"abbrev pub read-image : ℕ → ℕ → ℕ\n"
              f"read-image slide pc = little (loaded image {file} {vm} slide) pc")
    return [image, reader, *lines]


def checked_fetches(expected, idx, fields, permission, entry, start):
    file, size, vm, span, off, addr, length = fields
    maximum, initial = permission
    args = " ".join(map(str, fields))
    lines = []
    for j, (pc, word) in enumerate(sorted(expected.items())):
        lines.append(f"""
pub allowed-{j} : (slide : ℕ) → {vm} + {span} + slide ≤ 2 ^ 64 → slide % 4 ≡ 0 →
    checked-word image {file} {size} {vm} {initial} {maximum} slide ({pc} + slide) ≡ some {word}
allowed-{j} slide fits aligned =
    checked-fetch image {args} {pc} {word} {initial} {maximum} mapped-{idx}
        refl refl omega omega refl slide fits aligned (fetch-{j} slide fits)
""")
    target = vm + entry
    number = sorted(expected).index(target)
    lines.append(f"""
pub main-entry : (slide : ℕ) → {vm} + {span} + slide ≤ 2 ^ 64 → slide % 4 ≡ 0 →
    ({file} + 0 ≡ 0) × ({off} ≤ {entry}) × ({entry} + 3 < {off} + {length})
    × (translate {file} {vm} slide {entry} ≡ {start} + slide)
    × (checked-word image {file} {size} {vm} {initial} {maximum} slide
       (translate {file} {vm} slide {entry}) ≡ some {expected[target]})
main-entry slide fits aligned =
    let pc : translate {file} {vm} slide {entry} ≡ {target} + slide = omega in
    (refl, omega, omega, omega, rw pc (allowed-{number} slide fits aligned))
""")
    return lines


def facts(data, expected, trace, *, checked=False, start=None, emit_rx=None):
    magic, cpu, _, kind, count, length = struct.unpack_from("<6I", data)
    if (magic, cpu, kind) != (0xfeedfacf, 0x100000c, 2) or 32 + length > len(data):
        raise ValueError("expected a thin arm64 executable")
    pos = 32
    entries, permissions = [], []
    backed, sections, segments, text = [], [], [], []
    for _ in range(count):
        cmd, width = struct.unpack_from("<II", data, pos)
        if width < 8 or width % 8 or pos + width > 32 + length:
            raise ValueError("invalid load command")
        if cmd == 0x80000028 and checked:  # LC_MAIN
            if width != 24:
                raise ValueError("invalid LC_MAIN width")
            entries.append(struct.unpack_from("<Q", data, pos + 8)[0])
        if cmd == 0x19:  # LC_SEGMENT_64
            name, vm, span, file, size, maximum, initial, n, flags = struct.unpack_from("<16s4Q4I", data, pos + 8)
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
                        permissions.append((maximum, initial))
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
    if checked:
        if len(entries) != 1:
            raise ValueError("expected one LC_MAIN command")
        entry, = entries
        file, size, vm, span, off, addr, length = backed[idx]
        if file or entry < off or entry + 4 > off + length or entry + 4 > len(data):
            raise ValueError("entry outside file-backed __text")
        expected = dict(expected)
        expected.setdefault(vm + entry, struct.unpack_from("<I", data, entry)[0])
        if not trace:
            expected.setdefault(addr, struct.unpack_from("<I", data, off)[0])
        if start is None:
            start = vm + entry
    lines.extend(fetches(data, expected, idx, backed[idx], trace))
    if checked:
        lines.extend(checked_fetches(expected, idx, backed[idx], permissions[0], entry, start))
    if emit_rx is not None:
        lines.extend(emit_rx(idx, backed[idx], permissions[0]))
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
