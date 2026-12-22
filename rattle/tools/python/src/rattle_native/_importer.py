# SPDX-License-Identifier: Apache-2.0
"""Import a .rt file as a module, for a program that asks for it."""

import importlib.abc
import importlib.machinery
import os
import sys

from ._build import build


class _Loader(importlib.abc.Loader):
    def __init__(self, path, options):
        self.path = path
        self.options = options

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        name = module.__name__.rpartition(".")[2]
        built = build(self.path, name=name, **self.options)
        module.__file__ = str(built.module_file)
        code = compile(built.module_file.read_text(encoding="utf-8"), module.__file__, "exec")
        exec(code, module.__dict__)


class _Finder(importlib.abc.MetaPathFinder):
    def __init__(self, options):
        self.options = options

    def find_spec(self, fullname, path=None, target=None):
        name = fullname.rpartition(".")[2] + ".rt"
        for folder in sys.path if path is None else path:
            file = os.path.join(folder or os.getcwd(), name)
            if os.path.isfile(file):
                loader = _Loader(os.path.abspath(file), self.options)
                return importlib.machinery.ModuleSpec(fullname, loader, origin=file)
        return None


def install_import_hook(**options):
    """Let `import name` build name.rt if there is no such Python module.

    The options are build()'s. An import then runs the compiler on files in sys.path, so use this
    only for folders that you trust.
    """
    uninstall_import_hook()
    sys.meta_path.append(_Finder(options))


def uninstall_import_hook():
    """Undo install_import_hook(). Modules that were imported stay."""
    sys.meta_path[:] = [f for f in sys.meta_path if not isinstance(f, _Finder)]
