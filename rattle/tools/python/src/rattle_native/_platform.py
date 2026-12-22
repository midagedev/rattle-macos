# SPDX-License-Identifier: Apache-2.0
"""Everything that depends on the operating system. Only Apple Silicon macOS works today."""

import os
import platform
import re
import struct
import sys

SUPPORTED = "rattle-native works only on Apple Silicon Macs (arm64 macOS) today"
# The key of this system's settings: [tool.rattle-native.macos] in pyproject.toml.
NAME = "macos"
# The oldest system that the compiler and its standard library are made for.
OLDEST = (13, 0)
CACHE = "~/Library/Caches/rattle-native"
INSTALL_RATTLE = "brew install punnerud/rattle/rattle-macos"
INSTALL_RUST = "brew install rust"
INSTALL_CLANG = "xcode-select --install"
# The prebuilt standard library beside the compiler, and the target in its manifest.
BUNDLE = "share/rattle/rattle-lib-aarch64-macos"
TARGET = "aarch64-macos"


def problem():
    """Why this system can't be used, or None."""
    machine = platform.machine()
    if sys.platform == "darwin" and machine == "arm64":
        return None
    text = f"{SUPPORTED}, and this Python is {machine or 'unknown'} on {sys.platform}"
    if sys.platform == "darwin":
        text += ". On an Apple Silicon Mac, use an arm64 Python, not one under Rosetta"
    return text


def version():
    return platform.mac_ver()[0]


def library_name(crate):
    return f"lib{crate}.dylib"


def parse_version(text):
    if not isinstance(text, str) or not re.fullmatch(r"\d+(\.\d+){0,2}", text):
        raise ValueError(f"{text!r} is not a macOS version, such as '13.0'")
    major, _, rest = text.partition(".")
    return int(major), int(rest.split(".")[0] or 0)


def target_version(asked=None):
    """The oldest system to build for, never below what the standard library is made for."""
    given = asked or os.environ.get("MACOSX_DEPLOYMENT_TARGET")
    found = parse_version(given) if given else OLDEST
    if found < OLDEST:
        if asked:
            raise ValueError(f"macOS {asked} is too old: Rattle's library needs 13.0 or later")
        found = OLDEST
    return "%d.%d" % found


def target_environment(target):
    return {"MACOSX_DEPLOYMENT_TARGET": target}


def minimum_os(path):
    """The oldest system that a library says it runs on, from its LC_BUILD_VERSION."""
    with open(path, "rb") as file:
        data = file.read()
    magic, cpu, _, _, count = struct.unpack_from("<5I", data)
    if magic != 0xFEEDFACF or cpu != 0x0100000C:
        raise ValueError(f"{path} is not an arm64 Mach-O file")
    at = 32
    for _ in range(count):
        command, size = struct.unpack_from("<2I", data, at)
        if command == 0x32:
            system, found = struct.unpack_from("<2I", data, at + 8)
            if system == 1:
                return found >> 16, found >> 8 & 255
        at += size
    raise ValueError(f"{path} has no macOS version")


def wheel_tag(versions):
    """The wheel's platform. From macOS 11 a tag has only the major version, so 13.3 needs 14."""
    major, minor = max(tuple(version) for version in versions)
    return f"macosx_{major + bool(minor)}_0_arm64"
