# SPDX-License-Identifier: Apache-2.0
"""CRC-32 over any buffer or file, computed by a Rattle crate."""

from . import _rattle

__all__ = ["crc32", "crc32_file"]


def crc32(data):
    """The CRC-32 of a buffer of bytes."""
    with _rattle.crc32_start() as crc:
        _rattle.crc32_update(crc, data)
        return _rattle.crc32_value(crc)


def crc32_file(path):
    """The CRC-32 of a file, read in blocks."""
    with open(path, "rb") as file, _rattle.crc32_start() as crc:
        while True:
            block = file.read(1 << 16)
            if not block:
                return _rattle.crc32_value(crc)
            _rattle.crc32_update(crc, block)
