# SPDX-License-Identifier: Apache-2.0
"""Run the unmodified round_trip example at all eleven compression levels."""
import argparse
import os
from pathlib import Path
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time
import zlib

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "M7-writes"))
from measure import section


def selection(trace):
    # Discard failed speculative selection attempts before counting names.
    lines = trace.rsplit("native-object selection attempt begins (may be retried)", 1)[-1].splitlines()
    chosen = {row.split()[-1] for row in lines if row.startswith("native-arm64 selected ")}
    local = {row.split()[-1] for row in lines if row.startswith("native-local ")}
    # Hosted programs report selection on their merged object. Standalone
    # programs report the final selection after whole-program MIR rewriting.
    report = re.search(r"experimental ARM64 O3 object: (\d+) selected, (\d+) locally rewritten, (\d+) baseline, (\d+) total", trace)
    if report:
        selected, rewritten, baseline, total = map(int, report.groups())
        if selected + rewritten + baseline != total or not selected or not rewritten:
            raise ValueError("invalid hosted selection report")
    elif not re.search(r"native selection, [1-9]\d* optimized machine functions", trace):
        raise ValueError("missing native selection report")
    if not chosen or not local:
        raise ValueError("expected both selected functions and local rewrites")
    print(len(chosen), "selected functions,", len(local - chosen), "other functions with local rewrites")


def check(compiler, work, timing, streams):
    def run(*cmd, **options):
        return subprocess.run(cmd, cwd=work, check=True, timeout=1200, **options)

    manifest = HERE/"test.crates"
    entry = "round_trip"
    if streams:
        entry = "compress"
        lines = manifest.read_text().splitlines()[:-1]
        manifest = work/"compress.crates"
        lines.extend(["cli ../../../examples/zlib/cli/src/lib.rt core std",
                      "compress ../../../examples/zlib/compress/src/main.rt cli format zip core std"])
        manifest.write_text("".join(f"{n} {(HERE/path).resolve()} {' '.join(deps)}\n"
                                    for n, path, *deps in (row.split() for row in lines)))
    run(sys.executable, ROOT/"tools/rattle-mac/crates.py", "plan", manifest,
        ROOT/"library", work)
    rows = [row.split() for row in (work/"rattle.crates").read_text().splitlines()]
    if len(rows) != 18 + int(streams) or rows[-1][0] != entry:
        raise ValueError(rows)
    roots = [name+"="+",".join(args) for name, *args in rows]
    support = []
    for name in ("threads", "shim"):
        path = ROOT / f"compiler/backend/runtime/darwin/{name}.c"
        run("cc", "-arch", "arm64", "-O2", "-c", path, "-o", name+".o")
        support.append(name+".o")
    for mode in ("baseline", "native"):
        flags = ["--baseline"] if mode == "baseline" else ["-O3", "--whole-program"]
        obj = work/(mode+".o")
        with (work/(mode+".log")).open("w") as log:
            run(compiler, "build", "--target", "aarch64-macos", "--unproved", "--threads", "3",
                "--crate-name", entry, "--library-crates", "core,os,access,heap,global,alloc,std",
                "--notes", "--output", obj, *flags, *roots, stderr=log,
                env={**os.environ, "RATTLE_NATIVE_TRACE": "1"})
        run("cc", "-arch", "arm64", obj, *support, "-o", mode)
    validate(work, timing, streams)


def complete_stream(encoded, expected):
    reader = zlib.decompressobj()
    try:
        raw = reader.decompress(encoded, len(expected) + 1)
    except zlib.error:
        return False
    return raw == expected and reader.eof and not reader.unused_data and not reader.unconsumed_tail


def check_decoder():
    data = bytes(range(256))
    stream = zlib.compress(data)
    if not complete_stream(stream, data):
        raise ValueError("reference stream rejected")
    for bad in (stream[:-1], stream + b"x", stream + stream,
                stream[:-1] + bytes([stream[-1] ^ 1]), zlib.compress(data + b"x"),
                zlib.compress(data[::-1])):
        if complete_stream(bad, data):
            raise ValueError("invalid stream passed reference decoder")


def validate(work, timing, streams):
    def run(*cmd, **options):
        return subprocess.run(cmd, cwd=work, check=True, timeout=60, **options)

    expected = "compress" if streams else "round_trip"
    if (work/"rattle.crates").read_text().splitlines()[-1].split()[0] != expected:
        raise ValueError("wrong test program in retained directory")
    selection((work/"native.log").read_text())
    rng = random.Random(19)
    cases = [b"", b"A", b"Rattle"*9, "Måling 🍎".encode(), bytes(range(1, 256))*8,
             b"abcdef1234"*4096, bytes(rng.randrange(1, 256) for _ in range(40960))]
    modes = ("baseline", "native")
    reference = {}
    if streams:
        check_decoder()
        cases.append(bytes(range(256))*128)
    for mode in modes:
        exe = work/mode
        run("codesign", "--verify", "--strict", exe)
        if streams:
            for i, data in enumerate(cases):
                for level in range(11):
                    result = run(exe, str(level), input=data, capture_output=True)
                    if result.stderr or not complete_stream(result.stdout, data):
                        raise ValueError((mode, i, level, "invalid or incomplete stream"))
                    if reference.setdefault((i, level), result.stdout) != result.stdout:
                        raise ValueError((mode, i, level, "different compressed bytes"))
            if reference[5, 0] == reference[5, 9]:
                raise ValueError("level argument did not change the repetitive stream")
            print(mode, len(section(exe.read_bytes())), "text bytes, 88 streams passed", flush=True)
            continue
        for i, data in enumerate(cases):
            result = subprocess.run([exe, data], capture_output=True, timeout=60)
            if (result.returncode, result.stdout, result.stderr) != (0, b"", b""):
                raise ValueError((mode, i, result.returncode, result.stdout[:100], result.stderr[:200]))
        print(mode, len(section(exe.read_bytes())), "text bytes, 77 round trips passed", flush=True)
    if timing:
        samples = {name: [] for name in modes}
        for i in range(8):
            for mode in (modes if i % 2 == 0 else reversed(modes)):
                start = time.perf_counter_ns()
                for data in cases[-2:]:
                    if streams:
                        run(work/mode, "6", input=data, capture_output=True)
                    else:
                        run(work/mode, data, capture_output=True)
                if i >= 2:
                    samples[mode].append((time.perf_counter_ns()-start)/1e6)
        for mode in modes:
            print(mode, "median ms including two launches", statistics.median(samples[mode]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("compiler", type=Path, nargs="?")
    source.add_argument("--recheck", type=Path, help="validate a retained build directory")
    parser.add_argument("--timing", action="store_true")
    parser.add_argument("--streams", action="store_true", help="test the compress CLI against Python zlib")
    args = parser.parse_args()
    if args.recheck:
        validate(args.recheck.resolve(strict=True), args.timing, args.streams)
        sys.exit(0)
    work = Path(tempfile.mkdtemp(prefix="m6-zlib."))
    print(work, flush=True)
    check(args.compiler.resolve(strict=True), work, args.timing, args.streams)
