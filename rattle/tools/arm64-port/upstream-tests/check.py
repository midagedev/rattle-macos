# SPDX-License-Identifier: Apache-2.0
"""Count upstream test declaration sites and run selected baseline programs."""
import argparse
import ast
import collections
import csv
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

from grouped import cases

ROOT = Path(__file__).resolve().parents[3]
UPSTREAM = "3237c1496bb7566637d2bacf51c67d8c984d4e56"
SELECTED = {
    "arrays/cloned:cloned", "arrays/filled:filled", "language/comparisons:comparisons",
    "first_programs/bank:bank", "first_programs/game_of_life:game_of_life",
    "first_programs/word_frequency:word_frequency", "dialect/boxes:boxes",
    "library/formatting:opaque", "files:files", "buffer_lists:buffer_lists",
}


def terminate_when_ready(exe, run, work):
    # Match tests/defs.bzl: signal this child only, once stdout is nonempty.
    path = work / "ready"
    deadline = time.monotonic() + 30
    with path.open("wb") as output, (work / "stderr").open("wb") as errors:
        with subprocess.Popen([exe, run], cwd=work, stdin=subprocess.DEVNULL,
                              stdout=output, stderr=errors) as child:
            try:
                while child.poll() is None:
                    if path.stat().st_size:
                        child.terminate()
                        break
                    if time.monotonic() >= deadline:
                        raise subprocess.TimeoutExpired(child.args, 30)
                    time.sleep(0.01)
                child.wait(timeout=max(0, deadline - time.monotonic()))
            finally:
                if child.poll() is None:
                    child.kill()
    return subprocess.CompletedProcess(child.args, child.returncode, path.read_bytes(),
                                       (work / "stderr").read_bytes())


def build_program(work, crates):
    manifest = work / "case.crates"
    manifest.write_text(crates)
    exe = work / "program"
    with (work / "build.log").open("wb") as log:
        build = subprocess.run(["/opt/homebrew/bin/bash", ROOT / "tools/rattle-mac/build.sh",
                                manifest, "--jobs", "1", "-o", exe],
                               cwd=work, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
    if build.returncode:
        return False
    subprocess.run(["lipo", "-verify_arch", "arm64", exe], check=True)
    return True


def shell_test(folder, work):
    # The original files/* shell tests require these binaries in this order.
    roots = (["fields.rs", "in_dialect.rs", "no_clauses.rt", "signatures.rs"]
             if folder.name == "plain" else ["src/main.rt"])
    work.mkdir()
    scratch = work / "scratch"
    scratch.mkdir()
    programs = []
    for root in roots:
        name = Path(root).stem if root != "src/main.rt" else "same_file"
        build = work / name
        build.mkdir()
        if not build_program(build, f"{name} {folder / root} std\n"):
            return "fail", f"build failed: {name}"
        programs.append(build / "program")
    with (work / "run.log").open("wb") as log:
        env = dict(os.environ, TEST_TMPDIR=str(scratch))
        # Upstream uses GNU paste's implicit stdin when no file operand is supplied.
        if folder.name == "plain":
            env["PATH"] = "/opt/homebrew/opt/coreutils/libexec/gnubin:" + env["PATH"]
        try:
            result = subprocess.run(["/opt/homebrew/bin/bash", folder / "run.sh", *programs],
                                    env=env, cwd=work,
                                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                    timeout=30)
        except subprocess.TimeoutExpired:
            return "fail", "timeout"
    return ("fail" if result.returncode else "pass"), f"run.sh exited {result.returncode}"


def execute(folder, attrs, work):
    source = folder / attrs.get("root", "src/main.rt")
    if "root" not in attrs and not source.exists():
        source = folder / "src/main.rs"
    expected = (folder / attrs["output"]).read_bytes() if "output" in attrs else b""
    input_file = folder / attrs["input"] if "input" in attrs else Path(os.devnull)
    work.mkdir()
    run = work / "scratch"
    run.mkdir()
    if attrs.get("deps") == [":library", "//library/std"]:
        crates = f"library {folder / 'library.rt'} std\napp {source} library std\n"
    else:
        dependency = "std" if attrs.get("deps") else "core"
        name = attrs["name"].split(".")[0]
        crates = f"{name} {source} {dependency}\n"
    if not build_program(work, crates):
        return "fail", "build failed"
    exe = work / "program"
    (work / "expected").write_bytes(expected)
    try:
        if "signal" in attrs:
            result = terminate_when_ready(exe, run, work)
        else:
            env = os.environ.copy()
            env.pop("ALLOWING", None)  # programs/allowing/system would contact port 7.
            env.update(attrs.get("variables", {}))
            # Upstream redirects to real files. preadv and pwritev require seekable fds.
            with input_file.open("rb") as stdin, (work / "stdout").open("wb") as stdout:
                result = subprocess.run([exe, *(attrs.get("arguments") or [run])],
                                        stdin=stdin, stdout=stdout, stderr=subprocess.PIPE,
                                        cwd=work, env=env, timeout=300)
    except subprocess.TimeoutExpired:
        return "fail", "timeout"
    if "signal" in attrs:
        (work / "stdout").write_bytes(result.stdout)
    (work / "stderr").write_bytes(result.stderr)
    # Match the shell status used by upstream, including signals.
    status = result.returncode if result.returncode >= 0 else 128 - result.returncode
    if status != attrs.get("status", 0):
        return "fail", f"exit {result.returncode}"
    if (work / "stdout").read_bytes() != expected:
        return "fail", "stdout differs"
    return "pass", f"exit {result.returncode}, stdout {len(expected)} bytes"


def declarations(tests):
    for build in sorted(tests.rglob("BUILD.bazel")):
        folder = build.parent
        rel = folder.relative_to(tests)
        for node in ast.walk(ast.parse(build.read_text())):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id.endswith("_test")):
                continue
            kw = {k.arg: k.value for k in node.keywords}

            def literal(key):
                item = kw.get(key)
                return item.value if isinstance(item, ast.Constant) else None

            name = literal("name") or f"line-{node.lineno}"
            label = f"{rel}:{name}"
            yield rel.parts[0], label, node.func.id, folder, node.lineno, kw, literal("processor")


def attributes(kw):
    # Upstream tests/defs.bzl defines both constants as shell exit statuses.
    special = {"PANICKED": 132, "OVERFLOWED": 133}
    return {k: (special[v.id] if k == "status" and isinstance(v, ast.Name) and v.id in special
                else ast.literal_eval(v)) for k, v in kw.items()}


def select_case(group, suite, label, kw):
    keys = {"name", "srcs", "root", "input", "output", "status", "deps", "proved",
            "optimize_too", "interpret", "const_eval", "loopback"}
    if group == "smoke" and label not in SELECTED:
        return None
    if group == "lists":
        return attributes(kw) if label == "panic:panic" else None
    if group in {"dialect", "language", "library", "misc"}:
        if (label in SELECTED or label.startswith("programs/linux/")
                or suite in {"arrays", "buffer_lists", "first_programs", "files", "random"}):
            return None
        bucket = suite if suite in {"dialect", "language", "library"} else "misc"
        if group != bucket or set(kw) - keys - {"arguments", "variables"}:
            return None
        try:
            attrs = attributes(kw)
        except ValueError:
            return None
        # Tests with explicit processor requirements are filtered before selection.
        if attrs.get("deps") == ["//library/std"] or ("/assembly/" in label and "deps" not in kw):
            return attrs
        return None
    if group == "examples":
        if suite not in {"first_programs", "files", "random"} or label in SELECTED:
            return None
        attrs = attributes(kw)
        expected = [":library", "//library/std"] if label == "random/sample:app" else ["//library/std"]
        if attrs.get("deps") != expected or set(attrs) - keys:
            sys.exit(f"review upstream options for {label}")
        return attrs
    if group == "linux":
        if not label.startswith("programs/linux/"):
            return None
        attrs = {k: ast.literal_eval(v) for k, v in kw.items()}
        if (attrs.get("deps") != ["//library/std"] or set(attrs) - keys - {"signal"}
                or ("signal" in attrs and (attrs["signal"] != "TERM" or "input" in attrs))):
            sys.exit(f"review upstream options for {label}")
        return attrs
    if group == "core":
        if "deps" in kw or set(kw) - keys or "/assembly/" in label:
            return None
        try:
            return {k: ast.literal_eval(v) for k, v in kw.items()}
        except ValueError:
            return None
    if suite in {"arrays", "buffer_lists"} or label in SELECTED:
        attrs = {k: ast.literal_eval(v) for k, v in kw.items()}
        if attrs.get("deps") != ["//library/std"] or set(attrs) - keys:
            sys.exit(f"review upstream options for {label}")
        return attrs
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new folder for sources, logs and results")
    parser.add_argument("--inventory", action="store_true")
    parser.add_argument("--group", choices=["smoke", "sample", "core", "linux", "examples", "lists",
                                           "dialect", "language", "library", "misc"], default="smoke")
    parser.add_argument("--only", action="append", help="restrict a group to these exact labels")
    parser.add_argument("--shards", type=int, default=1)
    parser.add_argument("--shard", type=int, default=0, help="zero-based partition of selected programs")
    args = parser.parse_args()
    if not 0 <= args.shard < args.shards:
        parser.error("expected 0 <= shard < shards")
    if not args.inventory and (platform.system(), platform.machine()) != ("Darwin", "arm64"):
        parser.error("run natively on Apple Silicon")
    os.nice(10)
    out = args.output.resolve()
    out.mkdir()
    archive = out / "source.tar"
    subprocess.run(["git", "archive", "-o", archive, UPSTREAM, "tests", "third_party/*/tests/*"], cwd=ROOT, check=True)
    subprocess.run(["tar", "-xf", archive], cwd=out, check=True)
    archive.unlink()
    rows = list(declarations(out / "tests"))
    targets = {label for _, label, kind, *_ in rows if kind == "program_test"}
    if SELECTED - targets:
        sys.exit(f"missing tests: {SELECTED - targets}")
    ran = set()
    counts = collections.defaultdict(collections.Counter)
    for directory in (out / "tests").iterdir():
        if directory.is_dir():
            counts[directory.name] = collections.Counter()
    with (out / "cases.tsv").open("w", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(["suite", "label", "rule", "line", "status", "detail"])
        for index, (suite, label, kind, folder, line, kw, processor) in enumerate(rows):
            status, detail = "unrun", ""
            if kind == "program_test" and processor and processor.startswith("x86-64"):
                status, detail = "skip", f"requires {processor}"
            elif suite == "alignment" and kind == "realigned_test":
                status, detail = "skip", "requires alignment/realign/src/main.rt (x86_64-linux)"
            elif label == "deep:steps_test":
                status, detail = "skip", "requires deep/src/main.rt (x86_64-linux)"
            elif index % args.shards != args.shard or (args.only and label not in args.only):
                pass
            elif not args.inventory and args.group == "examples" and label in {
                    "files/plain:run_test", "files/same_file:run_test"}:
                status, detail = shell_test(folder, out / folder.name)
                print(label, status, detail, flush=True)
            elif kind == "program_test" and not args.inventory:
                expanded = cases(folder, label, line, kw) if args.group == "lists" else []
                if expanded:
                    batch = out / label.replace("/", "-").replace(":", "-")
                    batch.mkdir()
                    failures = []
                    with (batch / "members.tsv").open("w") as members:
                        for case in expanded:
                            verdict, reason = execute(folder, case, batch / case["name"])
                            print(label, case["name"], verdict, reason, flush=True)
                            print(case["name"], verdict, reason, sep="\t", file=members, flush=True)
                            if verdict != "pass":
                                failures.append(case["name"])
                    status = "fail" if failures else "pass"
                    detail = f"{len(expanded)} members"
                    if failures:
                        detail += ", failed: " + ", ".join(failures)
                attrs = select_case(args.group, suite, label, kw)
                if attrs is not None:
                    status, detail = execute(folder, attrs, out / label.replace("/", "-").replace(":", "-"))
                    print(label, status, detail, flush=True)
            if status in ("pass", "fail"):
                ran.add(label)
            counts[suite][status] += 1
            writer.writerow([suite, label, kind, line, status, detail])
            stream.flush()
    if args.only and set(args.only) - ran:
        parser.error(f"labels not run by this selection: {sorted(set(args.only) - ran)}")
    print("suite pass fail skip unrun")
    for suite, count in sorted(counts.items()):
        print(suite, count["pass"], count["fail"], count["skip"], count["unrun"])
    totals = sum(counts.values(), collections.Counter())
    print("total", totals["pass"], totals["fail"], totals["skip"], totals["unrun"])
    return int(bool(totals["fail"]))


if __name__ == "__main__":
    sys.exit(main())
