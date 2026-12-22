# SPDX-License-Identifier: Apache-2.0
"""Build a crate with library.sh and keep the result under a hash of everything that went in."""

import contextlib
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Dict, List, NamedTuple, Tuple

from . import _bindings, _platform, _toolchain
from ._version import __version__

PARTS = ("src", "specs", "lemmas", "proofs")
RESERVED = ("core", "os", "access", "heap", "global", "alloc", "std", "rattle_build_host")


class BuildError(RuntimeError):
    """The compiler, the prover or library.sh refused. The text has what it said."""


class Crate(NamedTuple):
    name: str
    root: str  # inside the crate's folder
    files: Dict[str, bytes]
    deps: Tuple[str, ...]
    origin: str


# ---------------------------------------------------------------------------------------- sources


def _crate_name(text):
    name = text.replace("-", "_")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) or name in RESERVED:
        raise ValueError(f"`{text}` can't name a crate: give name=, an identifier that std lacks")
    return name


def _read_crate(root, name, deps):
    """A crate's files. A root that isn't src/lib.rt is a crate of one file."""
    root = Path(os.path.abspath(root))
    if not root.is_file():
        raise FileNotFoundError(f"no Rattle crate at {root}")
    if root.parent.name != "src":
        return Crate(name, "src/lib.rt", {"src/lib.rt": root.read_bytes()}, deps, str(root))
    folder, files = root.parent.parent, {}
    for part in PARTS:
        for path in sorted(folder.joinpath(part).rglob("*")):
            if path.is_file() and not path.name.startswith("."):
                files[path.relative_to(folder).as_posix()] = path.read_bytes()
    if (folder / "BUILD.bazel").is_file():
        files["BUILD.bazel"] = (folder / "BUILD.bazel").read_bytes()
    return Crate(name, "src/" + root.name, files, deps, str(folder))


def _read_manifest(path):
    crates: List[Crate] = []
    for number, line in enumerate(path.read_text().splitlines(), 1):
        words = line.partition("#")[0].split()
        if not words:
            continue
        if len(words) < 2 or not words[1].endswith(".rt") or ":" in words[1]:
            raise ValueError(f"{path}:{number}: expected NAME ROOT.rt [DEPENDENCY...]")
        root = path.parent / os.path.expanduser(words[1])
        crates.append(_read_crate(root, _crate_name(words[0]), tuple(words[2:])))
    if not crates:
        raise ValueError(f"{path} lists no crate")
    return crates


def crate_root(path):
    """The root file of the crate at a path: a folder, a .rt file or a .crates file."""
    path = Path(path)
    if path.is_dir():
        if not (path / "src/lib.rt").is_file():
            raise FileNotFoundError(f"{path} has no src/lib.rt")
        return path / "src/lib.rt"
    if path.suffix not in (".rt", ".crates"):
        raise ValueError(f"{path} is not a crate's folder, a .rt file or a .crates file")
    return path


def read_crates(path, source, name, deps):
    if (path is None) == (source is None):
        raise TypeError("give a path or source=, and not both")
    if source is not None:
        if not name:
            raise TypeError("source= needs name=")
        files = {"src/lib.rt": source.encode()}
        return [Crate(_crate_name(name), "src/lib.rt", files, tuple(deps), "source")]
    root = crate_root(path)
    if root.suffix == ".crates":
        if name:
            raise TypeError("a .crates file names its crates, so name= has no use")
        return _read_manifest(root)
    if not name:
        named = root.resolve().parent.parent if root.parent.name == "src" else root
        name = named.name if named is not root else root.stem
    return [_read_crate(root, _crate_name(name), tuple(deps))]


# ------------------------------------------------------------------------------------------ cache


def cache_directory(cache=None):
    """The folder for builds: `cache`, else RATTLE_NATIVE_CACHE, else the user's cache folder."""
    path = cache or os.environ.get("RATTLE_NATIVE_CACHE") or _platform.CACHE
    path = Path(os.path.abspath(os.path.expanduser(path)))
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


@contextlib.contextmanager
def _locked(path):
    """An exclusive lock between threads and processes. It ends with the last process that has it."""
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield descriptor
    finally:
        os.close(descriptor)


def _seed(tools, store):
    """Copy the prebuilt standard library into the store, as build.sh does."""
    if not _toolchain.bundle_matches(tools):
        return
    manifest = json.loads((tools.bundle / "MANIFEST.json").read_text())
    for crate, key in manifest["crates"].items():
        target = store / "crates" / crate / key
        if not target.is_dir():
            partial = target.with_name(key + ".tmp")
            shutil.rmtree(partial, ignore_errors=True)
            shutil.copytree(tools.bundle / "crates" / crate / key, partial)
            partial.rename(target)


def _key(tools, crates, options):
    digest = hashlib.sha256(_toolchain.identity(tools).encode())
    digest.update(json.dumps(options, sort_keys=True).encode())
    for crate in crates:
        digest.update(json.dumps([crate.name, crate.root, crate.deps]).encode())
        for name, data in sorted(crate.files.items()):
            digest.update(f"\0{name}\0{hashlib.sha256(data).hexdigest()}".encode())
    return digest.hexdigest()[:32]


# ------------------------------------------------------------------------------------------ build


def _environment(tools, work, store, target, jobs):
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env.update(
        RATTLE_BIN=str(tools.rattle),
        RATTLE_SRC=str(tools.tree),
        RATTLE_STORE=str(store),
        RUSTC=tools.rustc,
        NUM_JOBS=str(jobs),
        TMPDIR=str(work),
    )
    env.update(_platform.target_environment(target))
    # Variables that only a Cargo build script should see.
    for name in ("TARGET", "HOST", "OUT_DIR"):
        env.pop(name, None)
    if sys.executable:  # rattle-build runs `python3`: use this one
        folder = work / "bin"
        folder.mkdir()
        python = folder / "python3"
        python.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} "$@"\n')
        python.chmod(0o755)
        env["PATH"] = f"{folder}{os.pathsep}{env.get('PATH', os.defpath)}"
    return env


def _run_library(tools, crates, work, store, target, verify, catch_panics, jobs, lock):
    rows = []
    for crate in crates:
        for name, data in crate.files.items():
            path = work / "crates" / crate.name / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        rows.append(" ".join([crate.name, f"crates/{crate.name}/{crate.root}", *crate.deps]))
    (work / "library.crates").write_text("\n".join(rows) + "\n")
    command = [str(tools.scripts / _toolchain.LIBRARY), "--dynamic"]
    if catch_panics:
        command.append("--catch-panics")
    if verify:
        command.append("--prove")
    command += ["--crates", str(work / "library.crates"), str(work / "out")]
    done = subprocess.run(
        ["/bin/bash", *command],
        env=_environment(tools, work, store, target, jobs),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        # The compiler's processes keep the lock, even if this process is killed.
        pass_fds=(lock,),
    )
    if done.returncode:
        text = done.stdout.decode(errors="replace")
        # Driver's `Error: "..."` is Rust's debug form of the message.
        text = text.replace("\\n", "\n").replace('\\"', '"')
        # A failure from the store names the folder of the build that failed first.
        for crate in crates:
            copy = rf"/[^\s\"']*/rattle-native-\w+/crates/{re.escape(crate.name)}(?=/)"
            if crate.origin.endswith(".rt"):  # a crate of one file
                copy += "/" + re.escape(crate.root)
            text = re.sub(copy, lambda _, origin=crate.origin: origin, text)
        raise BuildError(f"library.sh failed:\n{text.strip()}")


class Build:
    """A built crate: a folder with the module, its stub and the dylib."""

    def __init__(self, directory):
        self.directory = Path(directory)
        info = json.loads((self.directory / "build.json").read_text())
        self.name = info["name"]
        self.proved = info["proved"]
        self.minimum_os = tuple(info["minimum_os"])
        self.module_file = self.directory / (self.name + ".py")
        self.stub_file = self.directory / (self.name + ".pyi")
        self.library = self.directory / _platform.library_name(self.name)

    def __repr__(self):
        return f"<Build of {self.name}, {'proved' if self.proved else 'not proved'}>"

    def load(self):
        """The module. Loading the same build again gives the same module."""
        with _modules_lock:
            if self.directory not in _modules:
                spec = importlib.util.spec_from_file_location(self.name, self.module_file)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                _modules[self.directory] = module
            return _modules[self.directory]

    def copy_to(self, directory, module=None):
        """Copy the module, the stub and the dylib. Together they need only rattle-native."""
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        module = module or self.name
        copied = []
        for source, name in (
            (self.library, self.library.name),
            (self.module_file, module + ".py"),
            (self.stub_file, module + ".pyi"),
        ):
            # A new file, not new bytes in a file that a process may have mapped.
            partial = directory / f".{name}.{os.getpid()}"
            shutil.copy(source, partial)
            os.replace(partial, directory / name)
            copied.append(directory / name)
        return copied


_modules: Dict[Path, object] = {}
_modules_lock = threading.Lock()


def build(
    path=None,
    *,
    source=None,
    name=None,
    deps=("std",),
    free=None,
    verify=False,
    catch_panics=True,
    minimum_os=None,
    cache=None,
    jobs=2,
):
    """Build a Rattle crate as a dylib with a Python module, or return the cached build.

    path     a crate's folder (with src/lib.rt), one .rt file, or a .crates file
    source   the crate's text, in place of a path
    name     the crate's name, by default from the path
    deps     the library crates that it uses (a .crates file gives its own)
    free     {"Handle": "function"}, for a handle whose free function can't be told by its name
    verify   run the prover first and fail if a contract doesn't hold. This is slow the first time.
    catch_panics  a panic raises RattlePanic. False ends the process instead, and calls are a bit faster.
    minimum_os  the oldest system to run on: a macOS version, "13.0" by default
    cache    the folder for builds
    jobs     compiler processes and prover threads
    """
    if isinstance(deps, str):
        raise TypeError("deps is a list of names")
    crates = read_crates(path, source, name, deps)
    free = dict(free or {})
    target = _platform.target_version(minimum_os)
    tools = _toolchain.find()
    options = {
        "format": 1,
        "system": _platform.NAME,
        "minimum_os": target,
        "verify": bool(verify),
        "catch_panics": bool(catch_panics),
        "free": free,
    }
    options["version"] = __version__
    base = cache_directory(cache)
    entry = base / "builds" / _key(tools, crates, options)
    if entry.is_dir():
        return Build(entry)
    with _locked(base / "build.lock") as lock:
        if entry.is_dir():
            return Build(entry)
        store = base / f"store-{_toolchain.rattle_sum(tools.rattle)[:12]}"
        (store / "crates").mkdir(parents=True, exist_ok=True)
        # rattle-build locks the store with a folder. We have the lock, so an old one is left over.
        with contextlib.suppress(FileNotFoundError):
            os.rmdir(f"{store}.lock")
        _seed(tools, store)
        entry.parent.mkdir(exist_ok=True)
        # library.sh takes no spaces in a crate's path, and the cache's may have some.
        with tempfile.TemporaryDirectory(prefix="rattle-native-") as folder:
            work = Path(folder)
            jobs = max(1, int(jobs))
            _run_library(tools, crates, work, store, target, verify, catch_panics, jobs, lock)
            crate = crates[-1].name
            bindings = _bindings.read((work / "out/rattle_bindings.rs").read_text())
            dylib = work / "out" / _platform.library_name(crate)
            words = {"version": __version__, "proved": bool(verify), "free": free}
            info = {
                "name": crate,
                "proved": bool(verify),
                "minimum_os": _platform.minimum_os(dylib),
            }
            with tempfile.TemporaryDirectory(prefix="new-", dir=entry.parent) as partial:
                made = Path(partial) / "entry"
                made.mkdir()
                shutil.copy(dylib, made)
                text = _bindings.module(crate, dylib.name, bindings, **words)
                (made / f"{crate}.py").write_text(text, encoding="utf-8")
                text = _bindings.stub(crate, bindings, **words)
                (made / f"{crate}.pyi").write_text(text, encoding="utf-8")
                (made / "build.json").write_text(json.dumps(info))
                made.rename(entry)
    return Build(entry)
