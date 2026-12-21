# SPDX-License-Identifier: Apache-2.0
"""Native development regression. Every generated file lives in a private directory."""
from pathlib import Path
import os
import select
import signal
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[3]
FIX = ROOT / "tools/arm64-port/M4.3/crates"
BIN = Path(os.environ["RATTLE_BIN"]).resolve()
LIB = (FIX / "mylib/src/lib.rt").read_text()
APP = (FIX / "app/src/main.rt").read_text()


def run(*args, ok=0):
    p = sp.run(args, stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.STDOUT, timeout=180)
    if p.returncode != ok:
        raise RuntimeError(f"{args[0]} exited {p.returncode}: {p.stdout.decode()[-1800:]}")
    return p.stdout


def edit(path, text):
    tmp = Path("new")
    tmp.write_text(text)
    tmp.replace(path)


def execute(obj, expected, extra=()):
    run("cc", "-arch", "arm64", obj, *extra, "shim.o", "threads.o", "-o", "program")
    run("./program", ok=expected)


def stop(p):
    if p.poll() is None:
        try:
            os.killpg(p.pid, signal.SIGTERM)
            p.wait(timeout=5)
        except sp.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait(timeout=5)
        except ProcessLookupError:
            p.wait(timeout=5)


def session(mode):
    cmd = [BIN, "build", "--unproved", "--baseline", "--target", "aarch64-macos",
           "--threads", "1", "--crate-name", "app", "mylib=lib.rt", "app=app.rt,mylib"]
    edit("lib.rt", LIB)
    edit("app.rt", APP)
    cases = [(None, None, 42), ("lib.rt", LIB.replace("result ≤ 42", "result ≤ 43"), 42),
             ("lib.rt", LIB.replace("n + 1", "n + 0"), 41),
             ("lib.rt", LIB.replace("n + 1", "n + missing"), None),
             ("lib.rt", LIB, 42), ("app.rt", APP.replace("41", "39"), 40),
             ("lib.rt", LIB.replace("fn next", "fn step"), None),
             ("app.rt", APP.replace("next", "step"), 42)]
    if mode == "--incremental":
        cases.insert(1, (None, None, 42))
    compare_session(mode, cmd, cases)


def compare_session(mode, cmd, cases, extra=()):
    Path("live.o").unlink(missing_ok=True)
    with open("errors", "wb") as log:
        p = sp.Popen([*cmd, "--output", "live.o", mode], stdin=sp.PIPE, stdout=sp.PIPE,
                     stderr=log, bufsize=0, start_new_session=True)
        try:
            for i, (path, source, expected) in enumerate(cases):
                start = log.tell()
                if path:
                    edit(path, source)
                if i and mode == "--incremental":
                    p.stdin.write(b"\n")
                if not select.select([p.stdout], [], [], 90)[0]:
                    raise TimeoutError(f"{mode} round {i}")
                reply = os.read(p.stdout.fileno(), 128)
                errors = Path("errors").read_bytes()[start:]
                if reply != (b"failed\n" if expected is None else b"ok\n"):
                    raise RuntimeError(f"{mode} round {i}: {reply!r} {errors!r}")
                Path("clean.o").unlink(missing_ok=True)
                fresh = run(*cmd, "--output", "clean.o", ok=1 if expected is None else 0)
                if expected is None:
                    key, location = ((b"missing", b"lib.rt:") if "missing" in source
                                     else (b"next", b"app.rt:"))
                    for output in (errors, fresh):
                        if key not in output or location not in output:
                            raise ValueError(output)
                else:
                    execute("live.o", expected, extra)
                    execute("clean.o", expected, extra)
                print(mode, i, expected, flush=True)
        finally:
            stop(p)
            p.stdin.close()
            p.stdout.close()


def interrupt(sig, frame):
    raise SystemExit(128 + sig)


def main():
    os.nice(10)
    signal.signal(signal.SIGTERM, interrupt)
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        for name in ("shim", "threads"):
            run("cc", "-arch", "arm64", "-c", ROOT/f"compiler/backend/runtime/darwin/{name}.c")
        for mode in ("--incremental", "--watch"):
            session(mode)


if __name__ == "__main__":
    main()
