# SPDX-License-Identifier: Apache-2.0
"""Exercise calls crossing the native selector boundary and Darwin callbacks."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
root = here.parents[2]
quick = here.parent / "M5-quick"
runtime = root / "compiler/backend/runtime/darwin"
sys.path.insert(0, str(here.parent / "M7-writes"))
from measure import section


def program(obj, expected, runs=1):
    exe = obj.with_suffix("")
    subprocess.run(["cc", "-arch", "arm64", obj, runtime/"shim.c", runtime/"threads.c",
                    "-o", exe], check=True)
    for _ in range(runs):
        run = subprocess.run([exe], capture_output=True, timeout=30)
        if (run.returncode, run.stdout, run.stderr) != (expected, b"", b""):
            raise ValueError((obj.name, run.returncode, run.stdout, run.stderr))


def check_callback(obj, notes):
    selected = set(re.findall(r"^native-arm64 selected app::(\w+)$", notes, re.M))
    if not {"inc", "sub"} <= selected or {"twice", "apply", "last"} & selected:
        raise ValueError(("unexpected callback selection", selected))
    if "native-arm64 parameter-type app::apply" not in notes:
        raise ValueError("expected function-pointer fallback")
    asm = subprocess.check_output(["otool", "-tvV", obj], text=True)
    calls = re.findall(r'\bbl\s+"?app::apply(?:\.thunk)?"?$', asm, re.M)
    if len(calls) != 2:
        raise ValueError("expected two calls of apply")
    blocks = re.findall(r"^app::apply(?:\.thunk)?:\n((?:[0-9a-fA-F]+\s+[^\n]*\n)+)", asm, re.M)
    site, = [int(addr, 16) for block in blocks
             for addr in re.findall(r"^([0-9a-fA-F]+)\s+blr\s+x6$", block, re.M)]
    data = bytearray(obj.read_bytes())
    code = section(data)
    if code[site:site + 4] != bytes.fromhex("c0003fd6"):
        raise ValueError("unexpected indirect-call location")
    # Replace BLR X6 with MOV X6, XZR in a disposable object. Only the
    # first pointer call should fail. Direct calls use the same callee.
    code[site:site + 4] = bytes.fromhex("e6031faa")
    mutant = obj.with_name("skipped.o")
    mutant.write_bytes(data)
    program(mutant, 4)


def check_threads(obj, mode):
    asm = subprocess.check_output(["otool", "-tvV", obj.with_suffix("")], text=True)
    spawn, = re.findall(r"^_spawn:\n((?:[0-9a-fA-F]+[ \t]+[^\n]+\n)+)", asm, re.M)
    if mode == "baseline":
        # This runtime uses pthread_create directly. Its callback never
        # passes through rattle_darwin_thread in the C shim.
        if not re.search(r"\bbl\s+.*\b_pthread_create$", spawn, re.M):
            raise ValueError("expected direct pthread_create from baseline _spawn")
        return
    if not re.search(r"\bbl\s+_rattle_darwin_spawn$", spawn, re.M):
        raise ValueError("expected Darwin C callback path")

    # Count actual C-to-Rattle entries in a second link of the same object.
    # A successful program alone could be using a serial fallback.
    source = (runtime/"threads.c").read_text()
    site = "  start.enter(start.top, start.limit, start.entry, start.argument);"
    if source.count(site) != 1:
        raise ValueError("thread entry changed")
    trace = obj.with_suffix(".c")
    trace.write_text(source.replace(site, '  (void)write(2, "C", 1);\n' + site))
    exe = obj.with_suffix(".probe")
    subprocess.run(["cc", "-arch", "arm64", "-I", runtime, obj, runtime/"shim.c", trace,
                    "-o", exe], check=True)
    result = subprocess.run([exe], capture_output=True, timeout=30)
    if (result.returncode, result.stdout, result.stderr) != (0, b"", b"CC"):
        raise ValueError(("expected one pthread entry per join", result))


def with_native_counter(work, rows):
    # Give both sides of the first join the same candidate for selection.
    # The original fixture's C callback and atomic operations stay in place.
    source = (quick/"atomic.rt").read_text()
    if source.count("i += 1;") != 1:
        raise ValueError("counter loop changed")
    path = work/"mixed.rt"
    path.write_text(source.replace("i += 1;", "i = advance(i);") +
                    "\n#[inline(never)]\nfn advance(i: u64) -> u64 { i + 1 }\n")
    updated = []
    for row in rows:
        name, file, *deps = row.split()
        updated.append(" ".join([name, str(path) if name == "atomic" else file, *deps]))
    return updated


def compile_program(work, compiler, name, mode, inputs, atomic=False):
    obj = work / (name + ".o")
    flags = {"native": ["--target", "aarch64-macos", "-O3", "--whole-program"],
             "mir": ["--whole-program", "-O3", "--target", "aarch64-macos"],
             "baseline": ["--baseline", "--target", "aarch64-macos"],
             "dev": ["--target", "aarch64-macos"]}[mode]
    command = [compiler, "build", "--unproved", "--threads", "3", *flags, "--notes",
               "--crate-name", "atomic" if atomic else "app", "--output", obj, *inputs]
    built = subprocess.run(command, capture_output=True, text=True, timeout=1200,
                           stdin=subprocess.DEVNULL, env={**os.environ, "RATTLE_NATIVE_TRACE": "1"})
    if built.returncode:
        raise ValueError((name, built.stderr))
    notes = built.stderr
    section(obj.read_bytes())
    if mode == "native":
        if not re.search(r"native selection, \d+ optimized machine functions", notes):
            raise ValueError("missing native O3 report")
    elif mode == "mir":
        if "baseline emission, 0 optimized machine functions" not in notes:
            raise ValueError("missing MIR-only report")
    elif "experimental ARM64 O3 MIR" in notes or "native-arm64 " in notes:
        raise ValueError("unexpected O3 in baseline or development mode")
    program(obj, 0 if atomic else 42, 3 if atomic else 1)
    if atomic:
        check_threads(obj, mode)
        if mode == "native" and name.startswith("mixed"):
            if "native-arm64 selected atomic::advance" not in notes:
                raise ValueError("callback counter was not selected")
            if "native-arm64 parameter-type atomic::add" not in notes:
                raise ValueError("expected atomic fallback")
    if mode == "native" and not atomic:
        check_callback(obj, notes)
    print(name, "passed", flush=True)


def check(args, work):
    source = ["--library-crates", "core", f"core={root}/library/core/src/lib.rt",
              f"app={quick}/calls.rt,core"]
    for mode in ("native", "baseline"):
        compile_program(work, args.native, mode, mode, source)
    compile_program(work, args.native, "dev", "dev", source)
    if args.no_quick:
        for fuel in ("0", "1024"):
            name = "dev-fuel-" + fuel
            compile_program(work, args.native, name, "dev", ["--fuel", fuel, *source])
            if (work / (name + ".o")).read_bytes() != (work / "dev.o").read_bytes():
                raise ValueError(f"dev emitted different code with --fuel {fuel}")
    if args.mir:
        compile_program(work, args.mir, "mir", "mir", source)
    if args.guarded:
        compile_program(work, args.guarded, "guarded-dev", "dev", source)
    if args.atomic or args.mixed_threads:
        subprocess.run([sys.executable, root/"tools/rattle-mac/crates.py", "plan",
                        quick/"atomic.crates", root/"library", work], check=True)
        rows = (work/"rattle.crates").read_text().splitlines()
        for prefix, enabled in [("atomic", args.atomic), ("mixed", args.mixed_threads)]:
            if not enabled:
                continue
            selected = rows if prefix == "atomic" else with_native_counter(work, rows)
            inputs = ["--library-crates", "core,os,access,heap,global,alloc,std"]
            inputs.extend(name + "=" + ",".join(rest) for name, *rest in map(str.split, selected))
            for mode in ("native", "baseline"):
                compile_program(work, args.native, prefix + "-" + mode, mode, inputs, atomic=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("native", type=Path)
    parser.add_argument("--mir", type=Path)
    parser.add_argument("--guarded", type=Path)
    parser.add_argument("--no-quick", action="store_true", help="check the dev fuel cap on an archive without Quick")
    parser.add_argument("--atomic", action="store_true", help="also exercise Darwin thread callbacks")
    parser.add_argument("--mixed-threads", action="store_true", help="also use a native loop counter")
    with tempfile.TemporaryDirectory() as tmp:
        check(parser.parse_args(), Path(tmp))
