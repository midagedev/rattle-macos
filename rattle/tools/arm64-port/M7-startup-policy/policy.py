# SPDX-License-Identifier: Apache-2.0
"""Optional certificate after Validate.StartupPrefix in retained portable projects."""
import ast
from pathlib import Path
import struct

HERE = Path(__file__).resolve().parent


def blocks():
    src = (HERE / "StartupPolicy.antt").read_text()
    for name, offset, count in (("copy-args", 0xf0, 18), ("middle", 0x1b4, 103),
                                ("reserve-error", 0x368, 10), ("tail", 0x414, 8)):
        start = src.index("[", src.index("\n" + name + " = "))
        words = ast.literal_eval(src[start:src.index("]", start)+1])
        if len(words) != count:
            raise ValueError("bad policy template")
        yield offset, words


def supports(binary, symbols):
    """Additional policy test after the caller already checked prefix and suffix support."""
    pair = symbols(binary).get("_rattle_darwin_start")
    if not pair or len(binary) < 160:
        return False
    start = pair[0] - struct.unpack_from("<Q", binary, 128)[0]
    if start < 0 or start % 4:
        return False
    for offset, words in blocks():
        pos = start + offset
        if binary[pos:pos + 4*len(words)] != struct.pack(f"<{len(words)}I", *words):
            return False
    return True


def stage(src, lib):
    if "pub mod StartupPrefix" not in lib.splitlines():
        raise ValueError("stage StartupPrefix first")
    if "pub mod StartupPolicy" in lib.splitlines():
        raise ValueError("policy already staged")
    (src / "StartupPolicy.antt").write_bytes((HERE / "StartupPolicy.antt").read_bytes())
    return lib.replace("pub mod StartupPrefix\n", "pub mod StartupPrefix\npub mod StartupPolicy\n")
