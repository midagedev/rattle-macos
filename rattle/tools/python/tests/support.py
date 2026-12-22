# SPDX-License-Identifier: Apache-2.0
"""Shared by the tests. Builds go to RATTLE_NATIVE_CACHE if it is set, else to a temporary folder."""

import atexit
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent
RATTLE = PACKAGE.parents[1]
KIT = RATTLE / "tools/cargo/tests/boundary/rattle/kit"
TYPES = HERE / "crates/types"
MULTI = RATTLE / "tests/rattle-mac/library/multi/library.crates"

# RATTLE_NATIVE_INSTALLED=1 tests the package that is installed, and not the one in the checkout.
INSTALLED = os.environ.get("RATTLE_NATIVE_INSTALLED") == "1"
if not INSTALLED:
    sys.path.insert(0, str(PACKAGE / "src"))

if not os.environ.get("RATTLE_NATIVE_CACHE"):
    folder = tempfile.mkdtemp(prefix="rattle-native-tests-")
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    os.environ["RATTLE_NATIVE_CACHE"] = folder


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
