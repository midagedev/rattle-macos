# SPDX-License-Identifier: Apache-2.0
"""Optional certificate after Validate.StartupHelper in retained portable projects."""
import ast
from pathlib import Path
import struct

HERE = Path(__file__).resolve().parent


def blocks():
    src = (HERE / "StartupPrefix.antt").read_text()
    for name, offset, count in (("prefix", 0, 60), ("errors", 0x138, 21)):
        start = src.index("[", src.index("\n" + name + " = "))
        words = ast.literal_eval(src[start:src.index("]", start)+1])
        if len(words) != count:
            raise ValueError("bad prefix template")
        yield offset, words


def supports(binary, symbols):
    """Additional prefix test after the caller already checked suffix support."""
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
    if "pub mod StartupHelper" not in lib.splitlines():
        raise ValueError("stage StartupHelper first")
    if "pub mod StartupPrefix" in lib.splitlines():
        raise ValueError("prefix already staged")
    (src / "StartupPrefix.antt").write_bytes((HERE / "StartupPrefix.antt").read_bytes())
    return lib.replace("pub mod StartupHelper\n", "pub mod StartupHelper\npub mod StartupPrefix\n")
