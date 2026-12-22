# SPDX-License-Identifier: Apache-2.0
"""Shared by the tests. Builds go to RATTLE_NATIVE_CACHE if it is set, else to a temporary folder."""

import atexit
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent
RATTLE = PACKAGE.parents[1]
KIT = RATTLE / "tools/cargo/tests/boundary/rattle/kit"
TYPES = HERE / "crates/types"
PANICS = HERE / "crates/panics"
MULTI = RATTLE / "tests/rattle-mac/library/multi/library.crates"

# RATTLE_NATIVE_INSTALLED=1 tests the package that is installed, and not the one in the checkout.
INSTALLED = os.environ.get("RATTLE_NATIVE_INSTALLED") == "1"
if not INSTALLED:
    sys.path.insert(0, str(PACKAGE / "src"))

if not os.environ.get("RATTLE_NATIVE_CACHE"):
    folder = tempfile.mkdtemp(prefix="rattle-native-tests-")
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    os.environ["RATTLE_NATIVE_CACHE"] = folder


LOAD = "import sys, importlib.util as u\n" + (
    "def load(path, name='kit'):\n"
    "    spec = u.spec_from_file_location(name, path)\n"
    "    module = u.module_from_spec(spec)\n"
    "    spec.loader.exec_module(module)\n"
    "    return module\n"
    "kit = load(sys.argv[1])\n"
)

# A trap then ends the process through C's _exit with the signal's number, and macOS reports no crash.
QUIET = (
    "import ctypes, signal\n"
    "libc = ctypes.CDLL(None)\n"
    "libc.signal.argtypes = (ctypes.c_int, ctypes.c_void_p)\n"
    "libc.signal.restype = ctypes.c_void_p\n"
    "for trap in (signal.SIGILL, signal.SIGTRAP, signal.SIGSEGV, signal.SIGBUS):\n"
    "    libc.signal(trap, ctypes.cast(libc._exit, ctypes.c_void_p))\n"
)

crashes = unittest.skipUnless(
    os.environ.get("RATTLE_NATIVE_CRASH_TESTS") == "1",
    "it crashes a child process, for which macOS shows a dialog: set RATTLE_NATIVE_CRASH_TESTS=1",
)


def python(code, *arguments, env=None, **options):
    """Run code in a new interpreter that finds this copy of the package."""
    words = dict(os.environ)
    if not INSTALLED:
        words["PYTHONPATH"] = str(PACKAGE / "src")
    words.update(env or {})
    return subprocess.run(
        [sys.executable, "-W", "ignore::DeprecationWarning", "-c", code, *map(str, arguments)],
        env=words,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
        timeout=600,
        **options,
    )


def run_tests(name, **env):
    """Run a test module in a new interpreter, with this environment."""
    words = {**os.environ, **env}
    return subprocess.run(
        [sys.executable, "-B", "-m", "unittest", name],
        cwd=HERE,
        env=words,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
        timeout=600,
    )


# The value of a handle in a worker process has no address here.
in_process = unittest.skipIf(
    os.environ.get("RATTLE_NATIVE_ISOLATED") == "1", "it needs an address in this process"
)
