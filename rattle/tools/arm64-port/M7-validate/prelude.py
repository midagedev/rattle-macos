# SPDX-License-Identifier: Apache-2.0
"""Reuse only the fixed dependencies of the native parser in a trusted local cache."""
import errno
import hashlib
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def tree(path):
    if path.is_symlink():
        raise ValueError(f"unexpected symlink in validation dependencies: {path}")
    if path.is_file():
        return digest(path)
    if not path.is_dir():
        raise ValueError(f"missing validation dependency: {path}")
    return {p.name: tree(p) for p in path.iterdir()}


def fingerprint(data):
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def artifacts(name):
    for suffix in ("interface", "rtc", "contracts", "contracts.below",
                   "contracts.layouts", "contracts.records", "contracts.cache"):
        yield name + "." + suffix


def copy(src, dst):
    if src.is_dir():
        shutil.copytree(src, dst)
    else:
        shutil.copyfile(src, dst)


class Cache:
    """Never load program inputs, MIR contracts, generated modules or reports here."""

    def __init__(self, root):
        self.root = Path(root).resolve()
        self.reused = False

    def key(self, args):
        files = {str(p): tree(p) for p in self.inputs}
        return fingerprint([self.names, files, digest(args.work / "logic.hashes")])

    def restore(self, args, libraries, compiler, rules):
        # Restrict the cache to the six stable compiler crates. The driver
        # adds their contracts separately from the current program's MIR.
        self.names = [name for _, name, _ in rules]
        self.outputs = ["checked", *(p for name in self.names for p in artifacts(name))]
        self.inputs = [
            args.compiler, Path(__file__).resolve(), Path(__file__).resolve().parent.parent / "M7-grammar/check.py",
            compiler / "BUILD.bazel", *(folder for folder, _, _ in rules),
            args.logic / "sets", args.logic / "logic.hashes", args.logic / "checked",
            args.std / "std.object.words",
            *(root / file for name, root in libraries.items() for file in artifacts(name)),
        ]
        self.identity = self.key(args)
        location = self.root / self.identity
        if not (location / "manifest.json").is_file():
            return False
        # Verify the copy we are going to consume, and install only the
        # allowlisted files. Failure never turns into a successful proof.
        with TemporaryDirectory(dir=args.work) as temp:
            temp = Path(temp)
            try:
                manifest = json.loads((location / "manifest.json").read_text())
                for name in self.outputs:
                    copy(location / name, temp / name)
                if manifest != self.manifest(temp):
                    raise ValueError("validation dependency checksum mismatch")
            except (ValueError, OSError) as exc:
                print(f"Ignoring incomplete validation cache ({exc})", flush=True)
                return False
            # logic() created the working copy in this fresh directory.
            (args.work / "checked").rename(temp / "original-logic")
            for name in self.outputs:
                (temp / name).rename(args.work / name)
        self.reused = True
        print("Reusing checked logic and six compiler dependencies", flush=True)
        return True

    def manifest(self, folder):
        return {"inputs": self.identity,
                "outputs": fingerprint({p: tree(folder / p) for p in self.outputs})}

    def publish(self, args):
        if self.key(args) != self.identity:
            raise ValueError("compiler dependencies changed during validation")
        self.root.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=self.root) as tmp:
            ready = Path(tmp) / "ready"
            ready.mkdir()
            for name in self.outputs:
                copy(args.work / name, ready / name)
            (ready / "manifest.json").write_text(json.dumps(self.manifest(ready)) + "\n")
            try:
                ready.rename(self.root / self.identity)
            except OSError as exc:
                # Another process may have published the same dependencies.
                if exc.errno not in (errno.ENOTEMPTY, errno.EEXIST):
                    raise
