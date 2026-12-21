# SPDX-License-Identifier: Apache-2.0
"""Restart the compiler on crate graph changes, then edit each live graph."""
import os
from pathlib import Path
import shutil
import signal
import tempfile

from check import APP, BIN, LIB, ROOT, compare_session, edit, interrupt, run
from compiler import identity


def main():
    os.nice(10)
    signal.signal(signal.SIGTERM, interrupt)
    old = Path(os.environ["RATTLE_PREVIOUS_BIN"]).resolve(strict=True)
    if identity(old) == identity(BIN):
        raise ValueError("Supply two distinct compiler builds")
    with tempfile.TemporaryDirectory(prefix="Rattle ø ") as tmp:
        os.chdir(tmp)
        for name in ("shim", "threads"):
            run("cc", "-arch", "arm64", "-c", ROOT/f"compiler/backend/runtime/darwin/{name}.c")
        compiler = Path.cwd() / "kompilator æ"
        app = Path.cwd() / "mitt program.rt"
        lib = Path.cwd() / "tall ø.rt"
        for mode in ("--incremental", "--watch"):
            for stage, binary, dep, threads in [
                ("start", old, None, 1),
                ("add", old, "mylib", 1),
                ("flags", old, "mylib", 2),
                ("upgrade", BIN, "mylib", 2),
                ("rename", BIN, "renamed", 2),
                ("remove", BIN, None, 2),
            ]:
                print(stage, mode, flush=True)
                shutil.copy2(binary, "new-compiler")
                Path("new-compiler").replace(compiler)
                cmd = [compiler, "build", "--unproved", "--baseline", "--threads", str(threads),
                       "--target", "aarch64-macos", "--crate-name", "app"]
                if dep:
                    cmd.extend([f"{dep}={lib}", f"app={app},{dep}"])
                    edit(app, APP.replace("mylib", dep))
                    edit(lib, LIB)
                    cases = [(None, None, 42), (lib, LIB.replace("n + 1", "n + 0"), 41),
                             (lib, LIB.replace("result ≤ 42", "result ≤ 43"), 42)]
                else:
                    lib.unlink(missing_ok=True)
                    cmd.append(f"app={app}")
                    source = APP.replace("mylib::next(41)", "39")
                    edit(app, source)
                    cases = [(None, None, 39), (app, source.replace("39", "40"), 40)]
                compare_session(mode, cmd, cases)


if __name__ == "__main__":
    main()
