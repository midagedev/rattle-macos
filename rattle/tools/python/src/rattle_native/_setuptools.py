# SPDX-License-Identifier: Apache-2.0
"""A setuptools plugin: `[[tool.rattle-native.crates]]` in pyproject.toml puts built crates in the wheel.

setuptools calls finalize() through an entry point. A project without the table is left alone.
"""

import os
import re
from pathlib import Path

from . import _platform

KEYS = {"path", "module", "name", "deps", "free", "verify", "catch_panics"}


def _tables():
    try:
        import tomllib
    except ImportError:  # Python before 3.11: setuptools has its own
        from setuptools.compat.py310 import tomllib
    try:
        with open("pyproject.toml", "rb") as file:
            project = tomllib.load(file)
    except FileNotFoundError:
        return {}, None
    return project, project.get("tool", {}).get("rattle-native")


def _checked(project, table):
    from setuptools.errors import SetupError

    crates = table.get("crates")
    if set(table) - {"crates", _platform.NAME} or not isinstance(crates, list) or not crates:
        raise SetupError(
            f"[tool.rattle-native] takes a table `{_platform.NAME}` and one or more [[...crates]]"
        )
    system = table.get(_platform.NAME, {})
    if not isinstance(system, dict) or set(system) - {"minimum"}:
        raise SetupError(f"[tool.rattle-native.{_platform.NAME}] takes only `minimum`")
    for crate in crates:
        if not {"path", "module"} <= set(crate) or set(crate) - KEYS:
            raise SetupError(
                "[[tool.rattle-native.crates]] needs `path` and `module`, and takes "
                + ", ".join(sorted(KEYS - {"path", "module"}))
            )
        if not all(part.isidentifier() for part in crate["module"].split(".")):
            raise SetupError(f"[[tool.rattle-native.crates]]: {crate['module']!r} is not a module")
    needed = project.get("project", {}).get("dependencies", [])
    names = [re.split(r"[^A-Za-z0-9._-]", need.strip())[0] for need in needed]
    if "rattle-native" not in [re.sub(r"[-_.]+", "-", name).lower() for name in names]:
        raise SetupError(
            'the built modules import rattle_native: add "rattle-native" to [project] dependencies'
        )
    return crates


def _crate_files(crate):
    """The crate's sources, for the sdist."""
    from . import _build

    root = _build.crate_root(crate["path"])
    if root.suffix == ".crates":
        yield root
        lines = [line.partition("#")[0].split() for line in root.read_text().splitlines()]
        roots = [root.parent / words[1] for words in lines if len(words) > 1]
    else:
        roots = [root]
    for root in roots:
        if root.parent.name != "src":
            yield root
            continue
        folder = root.parent.parent
        for part in (*_build.PARTS, "BUILD.bazel"):
            for path in [folder / part, *sorted((folder / part).rglob("*"))]:
                if path.is_file() and not path.name.startswith("."):
                    yield path


def finalize(dist):
    project, table = _tables()
    if table is None:
        return
    crates = _checked(project, table)
    versions = []
    minimum = table.get(_platform.NAME, {}).get("minimum")

    from setuptools.command.bdist_wheel import bdist_wheel as wheel_base
    from setuptools.command.build_py import build_py as build_base
    from setuptools.command.sdist import sdist as sdist_base

    build_base = dist.cmdclass.get("build_py", build_base)
    sdist_base = dist.cmdclass.get("sdist", sdist_base)
    wheel_base = dist.cmdclass.get("bdist_wheel", wheel_base)

    class build_py(build_base):
        def _places(self):
            for crate in crates:
                package, _, name = crate["module"].rpartition(".")
                if self.editable_mode:
                    folder = self.get_package_dir(package)
                else:
                    folder = os.path.join(self.build_lib, *package.split("."))
                yield crate, folder, name

        def run(self):
            from . import _build

            super().run()
            made = {}
            for crate, folder, name in self._places():
                options = {
                    k: crate[k] for k in ("name", "free", "verify", "catch_panics") if k in crate
                }
                if "deps" in crate:
                    options["deps"] = tuple(crate["deps"])
                built = _build.build(crate["path"], minimum_os=minimum, **options)
                self.announce(f"rattle-native: {crate['module']} from {built!r}", level=2)
                key = os.path.join(folder, built.library.name)
                if made.setdefault(key, built.directory) != built.directory:
                    raise ValueError(f"two crates named {built.name} would share {key}")
                self._made = getattr(self, "_made", [])
                self._made += map(str, built.copy_to(folder, name))
                versions.append(built.minimum_os)

        def get_outputs(self, include_bytecode=True):
            return super().get_outputs(include_bytecode) + getattr(self, "_made", [])

    class sdist(sdist_base):
        def make_distribution(self):
            here = Path.cwd().resolve()
            for crate in crates:
                for path in _crate_files(crate):
                    name = os.path.relpath(path.resolve(), here)
                    if name.startswith(".."):
                        raise ValueError(
                            f"{path} is outside the project, so an sdist can't hold it"
                        )
                    self.filelist.append(name)
            self.filelist.sort()
            self.filelist.remove_duplicates()
            super().make_distribution()

    class bdist_wheel(wheel_base):
        def finalize_options(self):
            super().finalize_options()
            self.root_is_pure = False

        def get_tag(self):
            if not versions:
                return super().get_tag()
            return "py3", "none", _platform.wheel_tag(versions)

    dist.cmdclass.update(build_py=build_py, sdist=sdist, bdist_wheel=bdist_wheel)
    # The files go to platlib, though there is no extension module.
    dist.has_ext_modules = lambda: True
