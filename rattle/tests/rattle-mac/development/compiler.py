# SPDX-License-Identifier: Apache-2.0
"""Replace the compiler at one path and reuse a private build cache."""
from hashlib import sha256
import os
from pathlib import Path
import shutil
import tempfile

from check import APP, BIN, LIB, ROOT, run


def identity(binary):
    digest = sha256()
    with binary.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()[:12]


def main():
    os.nice(10)
    old = Path(os.environ["RATTLE_PREVIOUS_BIN"]).resolve()
    if identity(old) == identity(BIN):
        raise ValueError("Supply two distinct compiler builds")
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        compiler = Path.cwd() / "rattle"
        cache = Path.cwd() / "cache"
        os.environ.update(RATTLE_BIN=str(compiler), RATTLE_STORE=str(cache))
        os.environ.pop("RATTLE_LIB", None)
        Path("app.crates").write_text("mylib lib.rt\napp app.rt mylib\n")
        Path("app.rt").write_text(APP)
        for stage, binary, text, answer in [
            ("clean", old, LIB, 42),
            ("upgrade", BIN, LIB, 42),
            ("edit", BIN, LIB.replace("n + 1", "n + 0"), 41),
            ("rollback", old, LIB.replace("n + 1", "n + 0"), 41),
            ("restore", BIN, LIB, 42),
        ]:
            shutil.copy2(binary, "replacement")
            Path("replacement").replace(compiler)
            Path("lib.rt").write_text(text)
            Path("program").unlink(missing_ok=True)
            store = cache / f"store-{identity(binary)}"
            if stage in ("clean", "upgrade") and store.exists():
                raise RuntimeError(f"{stage}: expected a new store")
            output = run("/opt/homebrew/bin/bash", ROOT / "tools/rattle-mac/build.sh",
                         "app.crates", "-o", "program", "--jobs", "1")
            if not store.is_dir() or str(store).encode() not in output:
                raise RuntimeError(f"{stage}: wrong compiler store: {output[-1000:]}")
            run("./program", ok=answer)
            print(stage, store.name, answer, flush=True)


if __name__ == "__main__":
    main()
