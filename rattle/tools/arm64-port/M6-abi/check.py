# SPDX-License-Identifier: Apache-2.0
"""Relink a real baseline caller against seven selected leaves and one fallback."""
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
tree = here.parents[2]
o3 = here.parent / "M6-o3"
build = tree / "tools/rattle-mac/build.sh"
compiler = os.environ["RATTLE_BIN"]
sys.path[:0] = [str(here.parent / "M7-mir-step"), str(here.parent / "M7-writes")]
from boundary import checked, read_crate
from measure import section

NAMES = ("combine", "chain", "narrow", "minimum", "gap", "nested", "repeat", "fallback")


def host(root):
    # Stage the selector unchanged. Compile only the probe against the
    # existing M6-o3 dependency list and shared content-keyed build store.
    src = root / "probe"
    src.mkdir()
    for path in [here / "main.rt", here / "adapter.rt", o3 / "select.rt", o3 / "lower.rt"]:
        shutil.copyfile(path, src / path.name)
    lines = []
    for row in (o3 / "crates").read_text().splitlines():
        name, file, *deps = row.split()
        path = (o3 / file).resolve()
        if name == "probe":
            path = src / "main.rt"
        if name == "table_listings" and not path.is_file():
            tables = tree / "compiler/backend/abi/tables"
            body = subprocess.check_output([
                os.environ.get("ANTT", tree / "build/cargo-mac/release/antt"),
                "nf", "--whole", "--no-cache", tables / "assembly/src/Print.antt", "text"
            ], cwd=tree)
            path = root / "listings" / "lib.rt"
            path.parent.mkdir()
            path.write_bytes((tables / "listings/line.rt").read_bytes() + body.replace(b'"', b''))
        lines.append(" ".join([name, str(path), *deps]))
    manifest = root / "host.crates"
    manifest.write_text("\n".join(lines) + "\n")
    subprocess.run(["bash", build, manifest, "-o", root / "host"], check=True)


def inputs(root, obj):
    # The compiler and the baseline build read the same private source copy.
    path = root / "source.mir"
    subprocess.run([compiler, "mir", "--target", "aarch64-macos", "--threads", "1",
                    "--crate-name", "source", "--output", path, root / "app/source.rt"], check=True)
    data = path.read_bytes()
    version, = re.findall(rb"^rattle ([a-f0-9]{16}) mir\n", data)
    if not obj.startswith(b"rattle " + version + b" object\n"):
        raise ValueError("object and MIR compiler mismatch")
    start = 39 + struct.unpack_from("<Q", obj, 31)[0]
    checked(obj[39:start])
    limits = checked(obj[start:start + 12])
    items = read_crate(data, version, limits)
    expected = {b"source::" + name.encode(): name for name in NAMES}
    for key, (kind, name, packed) in items.items():
        if kind != "function":
            raise ValueError("unexpected MIR item")
        path = root / (expected.pop(name) + ".packed")
        path.write_bytes(key + struct.pack("<I", len(packed)) + packed)
    if expected:
        raise ValueError("missing source functions")
    (root / "body").write_bytes(obj[start + 12:])
    return obj[:start + 12]


def target(pc, word):
    return pc + 4 * (((word & 0x3ffffff) ^ 0x2000000) - 0x2000000)


def inspect(exe, variant):
    symbols = subprocess.check_output(["nm", "-n", exe], text=True)
    load = subprocess.check_output(["otool", "-l", exe], text=True)
    base, = re.findall(r"sectname __text\s+segname __TEXT\s+addr (0x[0-9a-fA-F]+)", load)
    text = section(exe.read_bytes())
    words = struct.unpack(f"<{len(text)//4}I", text)
    def offset(name):
        address, = re.findall(r"^([0-9a-fA-F]+) [Tt] " + re.escape(name) + "$", symbols, re.M)
        return int(address, 16) - int(base, 16)
    calls = {}
    for i, w in enumerate(words):
        if w >> 26 == 37:
            calls.setdefault(target(i*4, w), []).append(i*4)
    result = {}
    for name in NAMES:
        entry = offset("source::" + name)
        call, = calls[entry]
        first = entry // 4
        end = words.index(0xd65f03c0, first, first + 128)
        body = words[first:end+1]
        if body[5] >> 26 != 5 or target(entry + 20, body[5]) != offset("_overflow"):
            raise ValueError(f"wrong overflow target for {name}")
        if variant != "baseline" and name != "fallback":
            transfer = 0xaa0103e6 if variant == "bad" and name == "combine" else 0xaa0003e6
            if body[-4:] != (transfer, 0x910003bf, 0xa8c17bfd, 0xd65f03c0):
                raise ValueError(f"wrong X6 epilogue for {name}")
            edges = [(i, target(i * 4, w) // 4) for i, w in enumerate(body[7:-4], 7)
                     if w >> 26 == 5]
            exits = {"minimum": 2, "gap": 2, "nested": 3}.get(name, 1)
            if sum(to == len(body) - 4 for _, to in edges) != exits:
                raise ValueError(f"wrong exit count for {name}")
            back = [(i, to) for i, to in edges if to < i]
            if len(back) != int(name == "repeat") or any(to != 7 for _, to in back):
                raise ValueError(f"wrong backward jump for {name}")
        # Ignore only the relocated guard displacement.
        result[name] = (call, body[:5] + body[6:7], body[7:])
    return result


def expected(seed, bad=False):
    rows = []
    for x in (seed, (1 << 64) - 1, 0, 1, 1 << 63):
        for y in (1, 2, 0xffffffff, seed | 1):
            a, b = (x & 65535) + 65536, y & 65535
            z = y if bad else x ^ y
            gap = abs((x & 0xffffffff) - (y & 0xffffffff))
            nested = x if x <= y else x ^ y
            n = y & 63
            repeated = x ^ (n, 1, n + 1, 0)[n % 4]
            rows.append(f"{x} {y} {z} {(a-b)*b+a} {(x|y)&0xffffffff} {x//y} "
                        f"{min(x,y)} {gap} {nested} {repeated}\n")
    return "".join(rows)


def run(exe, variant):
    subprocess.run(["codesign", "--verify", exe], check=True)
    for seed in (7, 0x23456789abcdef01, (1 << 64) - 1):
        proc = subprocess.run([exe, str(seed)], capture_output=True, text=True, timeout=30, check=True)
        if proc.stdout != expected(seed, variant == "bad") or proc.stderr:
            raise ValueError(f"wrong call results for {variant} and seed {seed}")
    return inspect(exe, variant)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    host(root)
    app = root / "app"
    app.mkdir()
    for file in ("app.crates", "source.rt", "caller.rt"):
        shutil.copyfile(here / file, app / file)
    subprocess.run(["bash", build, app / "app.crates", "-o", root / "baseline"], check=True)
    baseline = run(root / "baseline", "baseline")
    work = root / "baseline.build"
    objects = [Path(p) for p in (work / "link.objects").read_text().splitlines()]
    index, = [i for i, p in enumerate(objects) if p.name == "source.object"]
    header = inputs(root, objects[index].read_bytes())
    subprocess.run([root / "host"], cwd=root, check=True)
    for variant in ("selected", "bad"):
        objects[index] = root / (variant + ".object")
        objects[index].write_bytes(header + (root / (variant + "-body")).read_bytes())
        linked = root / (variant + ".o")
        subprocess.run([compiler, "link", "--library-crates", "core,os,access,heap,global,alloc,std",
                        "--crate-name", "app", "--output", linked, "--unproved", "--target",
                        "aarch64-macos", *objects], check=True)
        cc = (work / "cc.cmd").read_text().splitlines()
        if len(cc) != 8 or Path(cc[3]).name != "app.linked.o" or cc[-2] != "-o":
            raise ValueError("unexpected macOS link inputs")
        exe = root / variant
        subprocess.run([*cc[:3], linked, *cc[4:-1], exe], check=True)
        actual = run(exe, variant)
        for name, (call, guard, code) in actual.items():
            old_call, old_guard, old_code = baseline[name]
            if call != old_call or guard != old_guard or (code == old_code) != (name == "fallback"):
                raise ValueError(f"unexpected caller, guard or function replacement for {name}")
    print("Rattle X6 ABI passed 420 selected calls, 60 fallback calls and wrong-result mutation")
