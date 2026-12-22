# SPDX-License-Identifier: Apache-2.0
"""Trace a verified source example through two MIR paths and a native link."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
root = here.parents[2]
sys.path.insert(0, str(here.parent / "M7-writes"))
from measure import section
from relocations import verify


def check_call_records(app, library, verdict):
    # This fixture uses an eight-byte symbol ID and one-byte name length.
    def record(data, name, length):
        start = data.index(name)
        if start < 9 or data[start-1] != len(name) or data.count(name) != 1:
            raise ValueError(f"ambiguous MIR record for {name!r}")
        if struct.unpack_from("<I", data, start + len(name))[0] != length:
            raise ValueError(f"unexpected record size for {name!r}")
        end = start + len(name) + 4 + length
        if end > len(data) or verdict.count(data[start-9:end]) != 1 or verdict.count(name) != 1:
            raise ValueError(f"verdict mismatch for {name!r}")
        return data[start-9:start-1], data[start:end]

    main_id, main = record(app, b"app::main", 58)
    next_id, _ = record(library, b"mylib::next", 56)
    if main_id == next_id or main[43:51] != next_id:
        raise ValueError("wrong MIR call target")
    if struct.unpack_from("<Q", main, 60)[0] != 41:
        raise ValueError("wrong MIR argument")
    # Check the rest of the call, independent of the crate's symbol ID.
    if hashlib.sha256(main[:43] + bytes(8) + main[51:]).hexdigest() != (
            "de26294fb8953e9f4206eee147e775db55c5dc4b2792c8b42b4483e70c3f86bd"):
        raise ValueError("unexpected app::main MIR fixture")


def trace(path):
    symbols = subprocess.check_output(["nm", path], text=True)
    addresses = {s: int(a, 16) for a, s in re.findall(r"^([0-9a-f]+) [tT] (\S+)$", symbols, re.M)}
    layout = subprocess.check_output(["otool", "-l", path], text=True)
    base = int(re.search(r"sectname __text\s+segname __TEXT\s+addr (0x\w+)", layout)[1], 16)
    text = section(path.read_bytes())
    start = addresses["app::main.thunk"]
    words = struct.unpack_from("<9I", text, start-base)
    if words[7] != 0xd2800520:
        raise ValueError(f"expected mov x0,#41, got {words[7]:#x}")
    return start+32, addresses["mylib::next.thunk"], words[8], addresses, text, base


def prove(folder, samples):
    source = here.parent / "M7-branches"
    config = json.loads((source / "antt-project.json").read_text())
    config["mounts"] = {k: str((source/v).resolve()) for k,v in config["mounts"].items()}
    (folder / "antt-project.json").write_text(json.dumps(config))
    src = folder / "src"
    shutil.copytree(source / "src", src)
    with (src / "Lib.antt").open("a") as out:
        for name, pc, target, word in samples:
            direction = "forward" if target >= pc else "backward"
            n = (target-pc)//4 if target >= pc else (pc-target)//4-1
            arg = min(pc, target)
            print(f"""
pub {name}-bytes : call_at {pc} {target} ≡ piece 4 {word}
{name}-bytes = call-code {pc} {target} {word % 67108864} (field-{direction} {arg} {n} omega)

pub {name}-reaches : Reaches 37 {pc} {target} (piece 4 {word})
unfolding call_at emit encode
{name}-reaches = rw (← {name}-bytes) (direct-{direction} {arg} {n} omega).1
""", file=out)
    subprocess.run([os.environ["ANTT"], "check", "--no-cache", "-j", "1", src], check=True)


def replay_arg(word):
    # A copied proof cache records paths from the original checkout.
    cache = os.getenv("RATTLE_PROVE_CACHE") or Path(os.getenv("XDG_CACHE_HOME") or Path.home()/".cache")/"rattle-prove"
    for key, actual in (("RATTLE_PROVE_KEY_CACHE", cache),
                        ("RATTLE_PROVE_KEY_SOURCE", os.getenv("RATTLE_SOURCE") or root)):
        old = os.getenv(key)
        if old and Path(word).is_relative_to(old):
            return str(Path(actual).resolve() / Path(word).relative_to(old))
    return word


def check_validation(report, image, verdict):
    """Require the proof driver to have validated this exact two-crate example."""
    wire = report["wire_checks"]
    if (report["executable_sha256"] != hashlib.sha256(image).hexdigest()
            or report["relink"]["sha256"] != report["executable_sha256"]
            or report["verdict_sha256"] != hashlib.sha256(verdict).hexdigest()
            or wire["verdict_sha256"] != report["verdict_sha256"]):
        raise ValueError("validation report refers to different files")
    if (wire["records"] != report["framed_functions"] + report["framed_declarations"]
            or wire["functions"] != report["framed_functions"]
            or wire["declarations"] != report["framed_declarations"]):
        raise ValueError("incomplete MIR record checks")
    if (report["entry"]["name"] != "app::main" or report["entry"]["result"] != 42
            or [f["name"] for f in report["functions"]] != ["mylib::next"]
            or [c["name"] for c in report["crates"]] != ["mylib"]
            or report["crates"][0]["positions"] != [report["functions"][0]["pos"]]):
        raise ValueError("missing entry or library coverage")
    entry = report["entry"]
    if not all(entry.get(field) is True for field in ("quoted_verdict", "object_layout", "object_recipes")):
        raise ValueError("missing verdict or loaded object proof")
    replay = report.get("verdict_replay", {})
    modules = report.get("verdict_modules", {})
    roles = {"entry-table", "entry-function", "entry-contract", "leaf-table", "leaf-function",
             "leaf-contract", "guarantee", "claim", "ensures"}
    if (replay.get("mir_sha256") != report["verdict_sha256"]
            or replay.get("compiler_sha256") != report["native_compiler_sha256"]
            or "Program.oantt" not in modules or replay.get("program_sha256") != modules["Program.oantt"]
            or replay.get("module_count") != sum("/" not in k for k in modules)
            or set(replay.get("selected_tags", {})) != roles):
        raise ValueError("incomplete or mismatched verdict replay")
    expected = {"VTyped", "VCrates", "VReplay", "VParsed", "VObjectCall", "VObjectIndex",
                "VObjectChecks", "VPreserve", "VStartup", "VStartupMemory", "VVerdictLink",
                "VUniqueOne", "VUniqueResults", "VObjectLayout", "VObjectRecipes"}
    for flag, names in (
            ("darwin_stack_suffix", {"VStartupHelper"}),
            ("darwin_stack_prefix", {"VStartupPrefix"}),
            ("darwin_stack_policy", {"VStartupPolicy", "VStartupCopy", "VStartupSettings",
                                     "VStartupLive", "VStartupSaves"}),
            ("startup_stubs", {"VStartupBindings", "VStartupStubs", "VStartupRegisters",
                               "VBoundWorld", "VFinal"})):
        if entry.get(flag):
            expected.update(names)
    if not expected.issubset(report["proof_artifacts"]):
        raise ValueError("missing native proof artifacts")
    return replay["module_count"], len(expected)


def check(work, typed=False):
    compiler = os.environ["RATTLE_BIN"]
    exe = work/"p"
    proof = work/"p.build/prove"
    if not exe.exists():
        mode = ["--validate-entry", "--validate-crate", "mylib"] if typed else ["--prove"]
        subprocess.run(["/opt/homebrew/bin/bash", root/"tools/rattle-mac/build.sh",
                        root/"tests/rattle-mac/prove-std.crates", *mode, "-o", exe], check=True)
    if exe.read_bytes() != (proof/"p").read_bytes() or not (proof/"p.mir").stat().st_size:
        raise ValueError("missing verdict MIR or changed driver executable")
    if typed:
        report, = (work/"p.build").glob("validation.*/proof/report.json")
        count, required = check_validation(json.loads(report.read_text()), exe.read_bytes(),
                                           (proof/"p.mir").read_bytes())
        print(f"Replayed {count} verdict modules and checked {required} required proof artifacts")
        subprocess.run([sys.executable, "-B", here.parent/"M7-validate/check_relink.py",
                        "--compiler", compiler, exe], check=True)
    objects = replay(work)
    obj = work/"linked.o"
    subprocess.run([compiler, "link", "--unproved", "--crate-name", "app", "--target",
                    "aarch64-macos", "--output", obj, *objects], check=True)
    check_artifacts(work, typed=typed)


def replay(work):
    proof = work/"p.build/prove"
    compiler = os.environ["RATTLE_BIN"]
    roots, objects = [], []
    for line in (proof/"objects.tsv").read_text().splitlines():
        if line.startswith("crate\t"):
            _, name, directory = line.split("\t")
            args = (Path(directory)/f"{name}.object.words").read_text().splitlines()
            args.remove("--baseline")
            args = [replay_arg(arg) for arg in args]
            roots.append(work/f"{name}.mir")
            args[args.index("--output")+1] = roots[-1]
            subprocess.run([compiler, "mir", *args], check=True)
            objects.append(Path(directory)/f"{name}.rto")
    end = work/"end"
    subprocess.run([compiler, "interpret", "--crate-name", "app", "--output", end, *roots], check=True)
    return objects


def check_artifacts(work, typed=False):
    exe, obj = work/"p", work/"linked.o"
    proof, end = work/"p.build/prove", work/"end"
    check_call_records((work/"app.mir").read_bytes(), (work/"mylib.mir").read_bytes(),
                       (proof/"p.mir").read_bytes())
    before, after = trace(obj), trace(exe)
    # These spans are fully resolved by the internal linker. External shim
    # calls are checked separately below because their words must change.
    for name, count in [("app::main.thunk", 15), ("mylib::next.thunk", 17), ("_overflow", 1)]:
        def words(info):
            offset = info[3][name] - info[5]
            if offset < 0 or offset % 4:
                raise ValueError(f"invalid text offset for {name}")
            return struct.unpack_from(f"<{count}I", info[4], offset)
        if words(before) != words(after):
            raise ValueError(f"unexpected link change in {name}")
    print("Matched 33 resolved instruction words across linking", flush=True)
    reloc = subprocess.check_output(["otool", "-rv", obj], text=True)
    verify(reloc, before, after)
    at = int(re.search(r"^([0-9a-f]+)\s+True\s+long\s+True\s+BR26\s+False\s+_rattle_linux_call$", reloc, re.M)[1], 16)
    if struct.unpack_from("<I", before[4], at)[0] != 0x94000000:
        raise ValueError("missing unresolved BL")
    foreign = struct.unpack_from("<I", after[4], at)[0]
    prove(work, [("object-call", *before[:3]), ("linked-call", *after[:3]),
                 ("shim-call", after[5]+at, after[3]["_rattle_linux_call"], foreign)])
    subprocess.run(["codesign", "-v", exe], check=True)
    subprocess.run([sys.executable, "-B", here.parent/"M7-mir-step/check.py",
                    "--artifacts", work/"mylib.mir", proof/"p.mir", obj, exe], check=True)
    subprocess.run([sys.executable, "-B", here.parent/"M7-allocation/check.py",
                    obj, exe], check=True)
    subprocess.run([sys.executable, "-B", here.parent/"M7-layout/check.py", exe], check=True)
    subprocess.run([sys.executable, "-B", here.parent/"M7-fixups/check.py", exe], check=True)
    subprocess.run([sys.executable, "-B", here.parent/"M7-compose/check.py",
                    exe, proof/"p.mir"], check=True)
    subprocess.run([sys.executable, "-B", here.parent/"M7-execution/check.py", work], check=True)
    if not typed:  # The typed build already ran the portable proof for this file.
        subprocess.run([sys.executable, "-B", here.parent/"M7-validate/check.py",
                        "--validate-entry", exe], check=True)
    check_execution(exe, end)


def check_execution(exe, end):
    if subprocess.run([exe], env=dict(os.environ, RATTLE_STACK_BYTES="262144"),
                      timeout=20).returncode != 42 or end.read_text() != "returned 42\n":
        raise ValueError("expected 42 from both paths")
    invalid = subprocess.run([exe], env=dict(os.environ, RATTLE_STACK_BYTES="lots"),
                             stderr=subprocess.PIPE, timeout=20)
    if invalid.returncode != -signal.SIGTRAP or b"RATTLE_STACK_BYTES is not a number" not in invalid.stderr:
        raise ValueError(f"unexpected stack configuration failure: {invalid.returncode}, {invalid.stderr!r}")
    print("Invalid stack configuration produced the expected diagnostic and SIGTRAP")
    print("Interpreter and signed executable returned 42. Checked three branch encodings plus the relocated calls.")


def check_literal(work, n):
    if not 0 <= n < 42:
        raise ValueError("mylib::next requires n < 42")
    shutil.copytree(here.parent/"M4.3/crates", work/"crates")
    app = work/"crates/app/src/main.rt"
    source = app.read_text()
    if source.count("mylib::next(41)") != 1:
        raise ValueError("unexpected fixture source")
    app.write_text(source.replace("mylib::next(41)", f"mylib::next({n})"))
    manifest = work/"test.crates"
    manifest.write_text((root/"tests/rattle-mac/prove-std.crates").read_text().replace(
        "../../tools/arm64-port/M4.3/crates/", "crates/"))
    subprocess.run(["/opt/homebrew/bin/bash", root/"tools/rattle-mac/build.sh",
                    manifest, "--prove", "-o", work/"p"], check=True)
    replay(work)
    subprocess.run([sys.executable, "-B", here.parent/"M7-execution/check.py",
                    work, "--literal", str(n)], check=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        if sys.argv[1:] in ([], ["--typed"]):
            check(Path(tmp), typed="--typed" in sys.argv)
        elif len(sys.argv) == 3 and sys.argv[1] == "--literal":
            check_literal(Path(tmp), int(sys.argv[2]))
        else:
            raise SystemExit("usage: check.py [--typed | --literal N]")
