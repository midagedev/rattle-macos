# SPDX-License-Identifier: Apache-2.0
"""python -m rattle_native build | check | doctor | new"""

import argparse
import sys
from pathlib import Path

from . import _build, _toolchain
from ._bindings import BindingError
from ._version import __version__

PYPROJECT = """\
[build-system]
requires = ["setuptools>=77", "rattle-native>={version}"]
build-backend = "setuptools.build_meta"

[project]
name = "{name}"
version = "0.1.0"
requires-python = ">=3.9"
dependencies = ["rattle-native>={version}"]

[tool.setuptools.packages.find]
where = ["src"]

[[tool.rattle-native.crates]]
path = "rattle/{crate}"
module = "{crate}._rattle"
"""

INIT = """\
from ._rattle import count_byte

__all__ = ["count_byte"]
"""

LIB = """\
//! Functions for Python. A function crosses the boundary if it is `extern "C"` and `no_mangle`.

/// How many times `what` is in `bytes`.
#[unsafe(no_mangle)]
pub extern "C" fn count_byte(bytes: &[u8], what: u8) -> usize {
    let mut n = 0;
    for &x in bytes {
        if x == what {
            n += 1;
        }
    }
    n
}
"""


def _new(arguments):
    folder = Path(arguments.path)
    crate = _build._crate_name(folder.resolve().name)
    if folder.exists() and any(folder.iterdir()):
        raise FileExistsError(f"{folder} is not empty")
    words = {"name": folder.resolve().name, "crate": crate, "version": __version__}
    for path, text in (
        ("pyproject.toml", PYPROJECT.format(**words)),
        (f"src/{crate}/__init__.py", INIT),
        (f"src/{crate}/py.typed", ""),
        (f"rattle/{crate}/src/lib.rt", LIB),
        (".gitignore", "_rattle.py\n_rattle.pyi\n*.dylib\nbuild/\ndist/\n*.egg-info/\n"),
    ):
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_text(text, encoding="utf-8")
    print(f"{folder}: a package with one crate, rattle/{crate}")
    print(
        f"try: pip install {folder} && python -c 'import {crate}; "
        f'print({crate}.count_byte(b"a b c", 32))\''
    )
    return 0


def _doctor(arguments):
    ok = True
    for finding in _toolchain.doctor():
        mark = "ok" if finding.ok else "note" if finding.optional else "MISSING"
        print(f"{mark:8}{finding.name}: {finding.text}")
        ok &= finding.ok or finding.optional
    print("Ready to build." if ok else "Not ready to build.")
    return 0 if ok else 1


def _options(arguments):
    free = {}
    for word in arguments.free:
        handle, equals, function = word.partition("=")
        if not equals:
            raise ValueError(f"--free takes HANDLE=FUNCTION, not {word}")
        free[handle] = function
    options = {"name": arguments.name, "free": free, "minimum_os": arguments.minimum_os}
    options["catch_panics"] = not arguments.no_catch_panics
    if arguments.deps is not None:
        options["deps"] = tuple(filter(None, arguments.deps.split(",")))
    return {**options, "jobs": arguments.jobs}


def _do_build(arguments):
    built = _build.build(arguments.path, verify=arguments.verify, **_options(arguments))
    for path in built.copy_to(arguments.output):
        print(path)
    if not built.proved:
        print("not proved: --verify runs the prover", file=sys.stderr)
    return 0


def _check(arguments):
    print("proving. The first run also proves the library crates that it uses.", file=sys.stderr)
    built = _build.build(arguments.path, verify=True, **_options(arguments))
    print(f"{built.name}: rattle-prove accepted the crate's contracts (its MIR, not the dylib)")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m rattle_native")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="write a crate's module, stub and dylib to a folder")
    build.add_argument("-o", "--output", default=".", help="the folder (default: this one)")
    build.add_argument("--verify", action="store_true", help="run the prover first")
    build.set_defaults(run=_do_build)
    check = commands.add_parser("check", help="run the prover on a crate, and build it")
    check.set_defaults(run=_check)
    for command in (build, check):
        command.add_argument("path", help="a crate's folder, a .rt file or a .crates file")
        command.add_argument("--name", help="the crate's name (default: from the path)")
        command.add_argument("--deps", help="library crates, with commas (default: std)")
        command.add_argument("--free", action="append", default=[], metavar="HANDLE=FUNCTION")
        command.add_argument("--minimum-os", help="the oldest macOS to run on (default: 13.0)")
        command.add_argument(
            "--no-catch-panics", action="store_true", help="a panic ends the process"
        )
        command.add_argument("--jobs", type=int, default=2)
    doctor = commands.add_parser("doctor", help="look for each tool that a build needs")
    doctor.set_defaults(run=_doctor)
    new = commands.add_parser("new", help="write a package with a Rattle crate")
    new.add_argument("path")
    new.set_defaults(run=_new)
    arguments = parser.parse_args(argv)
    try:
        return arguments.run(arguments)
    except (
        BindingError,
        _build.BuildError,
        _toolchain.ToolError,
        OSError,
        ValueError,
        TypeError,
    ) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
