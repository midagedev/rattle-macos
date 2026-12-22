# SPDX-License-Identifier: Apache-2.0
"""Build Rattle crates and call them from Python. Only Apple Silicon macOS works today.

Only the checks of rattle-prove (verify=True) prove anything, and only about the crate's MIR.
The machine code, the dylib, the C ABI and this package are not proved.
"""

from . import _platform

if _platform.problem():
    raise ImportError(_platform.problem())

from ._bindings import BindingError
from ._runtime import Handle, RattleCrashed, RattleError, RattlePanic, Struct
from ._version import __version__

__all__ = [
    "BindingError",
    "Build",
    "BuildError",
    "Handle",
    "Isolation",
    "Mismatch",
    "MismatchWarning",
    "RattleCrashed",
    "RattleError",
    "RattlePanic",
    "ResultMismatch",
    "Struct",
    "ToolError",
    "__version__",
    "build",
    "doctor",
    "isolated",
    "install_import_hook",
    "mismatch_count",
    "uninstall_import_hook",
]

_LATER = {
    "Build": "_build",
    "BuildError": "_build",
    "build": "_build",
    "ToolError": "_toolchain",
    "doctor": "_toolchain",
    "Isolation": "_isolation",
    "Mismatch": "_isolation",
    "MismatchWarning": "_isolation",
    "ResultMismatch": "_isolation",
    "isolated": "_isolation",
    "mismatch_count": "_isolation",
    "install_import_hook": "_importer",
    "uninstall_import_hook": "_importer",
}


def __getattr__(name):
    # A program that only calls a built module doesn't load the build code.
    if name in _LATER:
        import importlib

        return getattr(importlib.import_module("." + _LATER[name], __name__), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
