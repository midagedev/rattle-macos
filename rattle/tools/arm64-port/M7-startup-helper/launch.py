# SPDX-License-Identifier: Apache-2.0
"""Optional helper composition. Stage only after the full portable entry library."""
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent

IMPORTS = """from Validate.StartupHelper use Code as HelperCode, Mapping, SizeOK,
    length as helper-length, top as helper-top, limit as helper-limit,
    success as helper-success, failure as helper-failure, result as helper-result,
    returned as helper-returned, failed-map, failed-protect, failed-null
from Validate.Startup use head as helper-head, block as helper-block, resumed as helper-resume
from Validate.FetchSlide use shifted as helper-fetch
from std.Option use some
"""


def render(lib, top):
    """Extend a portable Lib.antt containing Launch for the supplied entry."""
    count, answer = top["stack_bytes"], top["result"]
    if type(count) is not int or count not in (208, 224) or type(answer) is not int or not 0 <= answer < 256:
        raise ValueError("expected a validated u8 entry with known frame sizes")
    if "pub through-launch :" not in lib or "pub mod StartupHelper" in lib:
        raise ValueError("expected a complete entry library before staging the helper")
    marker = "pub mod StartupMemory\n"
    if lib.count(marker) != 1:
        raise ValueError("expected one startup memory module")
    lib = lib.replace(marker, marker + "pub mod StartupHelper\n" + IMPORTS)
    proof = (HERE / "HelperLaunch.antt").read_text()
    return lib + "\n" + proof.replace("STACK_BYTES", str(count)).replace("RETURN_BYTE", str(answer))


def stage(src, lib, top):
    """Also install the optional certificate. Unsupported suffixes fail in AnTT."""
    text = render(lib, top)
    shutil.copyfile(HERE / "StartupHelper.antt", src / "StartupHelper.antt")
    return text


def supports(binary, symbols):
    """Conservative selector for optional use. The kernel rechecks every word.

    Pass the same symbol lookup function as for M7-startup. A required check
    must reject False, and any failure after selection is fatal.
    """
    import ast
    import struct

    candidate = symbols(binary).get("_rattle_darwin_start")
    if candidate is None:
        return False
    pc, _ = candidate
    if len(binary) < 256:
        return False
    # __TEXT is the second command, after the 72-byte __PAGEZERO.
    text = 104
    if struct.unpack_from("<II", binary, 32) != (0x19, 72):
        return False
    if struct.unpack_from("<I", binary, text)[0] != 0x19:
        return False
    base, span, file, size = struct.unpack_from("<QQQQ", binary, text + 24)
    if file != 0 or pc < base or pc % 4 or size > span or size > len(binary):
        return False
    template = (HERE / "StartupHelper.antt").read_text()
    for name, offset, count in (("sizing", 0x350, 6), ("suffix", 0x390, 33), ("epilogue", 0x18c, 10)):
        # Read the literal word lists once from the checked-in theorem.
        start = template.index("[", template.index("\n" + name + " = "))
        expected = ast.literal_eval(template[start:template.index("]", start) + 1])
        if len(expected) != count:
            raise ValueError(f"invalid checked-in helper block {name}")
        pos = pc - base + offset
        if pos + 4 * count > size or struct.unpack_from(f"<{count}I", binary, pos) != tuple(expected):
            return False
    return True
