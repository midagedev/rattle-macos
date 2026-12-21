# SPDX-License-Identifier: Apache-2.0
"""Check Rattle's LC_DYLD_INFO_ONLY pointer runs on the signed M7 fixture."""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def require(ok, message):
    if not ok:
        raise ValueError(message)


def commands(data):
    magic, cpu, _, kind, count, length = struct.unpack_from("<6I", data)
    require((magic, cpu, kind) == (0xfeedfacf, 0x100000c, 2), "arm64 executable required")
    p, limit = 32, 32 + length
    require(limit <= len(data), "short commands")
    segments = []
    info = None
    for _ in range(count):
        require(p + 8 <= limit, "truncated command")
        cmd, size = struct.unpack_from("<II", data, p)
        require(size >= 8 and size % 8 == 0 and p + size <= limit, "bad command")
        if cmd == 0x19:
            require(size >= 72, "short segment")
            name, vm, span, file, n, maximum, initial = struct.unpack_from("<16s4Q2I", data, p+8)
            require(n <= span and file+n <= len(data) and vm+span <= 2**64, "bad segment")
            segments.append((name.rstrip(b"\0"), vm, file, n, maximum, initial))
        elif cmd == 0x80000022:
            require(size == 48 and info is None, "invalid dyld info")
            info = struct.unpack_from("<II", data, p+8)
        elif cmd in (0x80000034, 0x22):
            raise ValueError("unsupported fixup format")
        p += size
    require(p == limit and info and [s[0] for s in segments] ==
            [b"__PAGEZERO", b"__TEXT", b"__DATA_CONST", b"__DATA", b"__LINKEDIT"], "unexpected layout")
    start, size = info
    _, _, file, n, _, _ = segments[-1]
    require(file <= start < start+size <= file+n, "rebase outside linkedit")
    return segments, data[start:start+size]


def decode(stream, segments, data):
    p = 1
    require(stream[:1] == b"\x11", "pointer type required")
    _, text, _, length, maximum, initial = segments[1]
    require(maximum == initial == 5, "expected RX text")
    end = text + length

    def uleb():
        nonlocal p
        result = 0
        for shift in range(0, 64, 7):
            require(p < len(stream), "short ULEB")
            byte = stream[p]
            p += 1
            result |= (byte & 127) << shift
            if byte < 128:
                require(result < 2**64 and (shift == 0 or byte), "invalid ULEB")
                return result
        raise ValueError("long ULEB")

    previous = end
    rows = []
    segment = None
    while p < len(stream):
        op = stream[p]
        p += 1
        if not op:
            require(len(stream) - p < 8 and not any(stream[p:]) and rows, "bad DONE")
            return rows
        if op in (0x22, 0x23):
            segment, off = segments[op & 15], uleb()
            continue
        require(segment, "missing segment")
        if op == 0x30:
            off += uleb()
            continue
        require(0x51 <= op <= 0x60, "unsupported opcode")
        count = uleb() if op == 0x60 else op & 15
        _, vm, file, n, maximum, initial = segment
        require(maximum == initial == 3 and 0 < count and off + 8*count <= n, "invalid run")
        for i in range(count):
            slot = vm + off + 8*i
            pos = file + off + 8*i
            target, = struct.unpack_from("<Q", data, pos)
            require(slot >= previous and slot % 8 == 0 and text <= target < end, "invalid pointer")
            rows.append((slot, target, text, end, vm, n, file, off, count, i, pos))
            previous = slot + 8
        off += 8 * count
    raise ValueError("missing DONE")


def reference(exe):
    log = subprocess.check_output(["xcrun", "dyld_info", "-fixups", exe], text=True)
    result = []
    for line in log.splitlines():
        fields = line.split()
        if "rebase" in fields:
            require(len(fields) == 5 and fields[3] == "rebase", "unexpected dyld_info output")
            result.append((int(fields[2], 16), int(fields[4], 16)))
    return sorted(result)


def theorem(label, row):
    slot, target, text, end, vm, n, file, off, count, i, pos = row
    args = f"{text} {end} {vm} {n} {file}"
    return f"""
pub {label} : Safe {args} {pos} {slot} {target}
{label} = safe-run {args} {off} {count} {i} {target} refl
"""


def verify(rows):
    config = json.loads((HERE.parent/"M7-steps/antt-project.json").read_text())
    config["mounts"] = {k: str((HERE.parent/"M7-steps"/v).resolve()) for k,v in config["mounts"].items()}
    config["name"] = "Fixups"
    src = (HERE/"Lib.antt").read_text()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"antt-project.json").write_text(json.dumps(config))
        (root/"src").mkdir()
        path = root/"src/Lib.antt"
        path.write_text(src + "".join(theorem(f"slot-{i}", row) for i, row in enumerate(rows)))
        cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-cache", "--no-advice", path]
        subprocess.run(cmd, check=True, timeout=180)
        mutants = {}
        for label, index, value in [("wrong-slot", 0, rows[0][0]+8),
                                    ("outside-text", 1, rows[0][3]),
                                    ("past-run", 8, 0),
                                    ("wrong-file", 10, rows[0][10]+8)]:
            row = list(rows[0])
            row[index] = value
            mutants[label] = theorem(label, row)
        path.write_text(src + "".join(mutants.values()))
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        log = res.stdout + res.stderr
        require(res.returncode == 1 and all(f"in `{name}`" in log for name in mutants), log[:800])


def main(exe):
    subprocess.run(["codesign", "-v", exe], check=True)
    data = exe.read_bytes()
    segments, stream = commands(data)
    rows = decode(stream, segments, data)
    require([row[:2] for row in rows] == reference(exe), "rebase disagreement")
    require({0x100004010, 0x100004070} <= {row[1] for row in rows}, "missing trace targets")
    for bad in (b"\x12"+stream[1:], b"\x11\x22\x80", b"\x11\x21\0\x51\0",
                b"\x11\x22\0\x60\xff\x7f\0", stream.rstrip(b"\0"), stream+b"\x51"):
        try:
            decode(bad, segments, data)
        except ValueError:
            continue
        raise ValueError("bad stream accepted")
    verify(rows)
    print(f"{len(rows)} rebases match dyld_info and pass AnTT, rejected six streams and four claims")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: check.py SIGNED_TRACE_EXECUTABLE")
    main(Path(sys.argv[1]))
