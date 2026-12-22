# SPDX-License-Identifier: Apache-2.0
"""Generate independent AnTT certificates from a MIR literal and linked word list."""
import re
import subprocess
from pathlib import Path


def linked_words(executable: Path, symbol: str) -> list[int]:
    """Read 17 little-endian instruction words starting at a Mach-O text symbol."""
    symbols = subprocess.check_output(["nm", "-n", executable], text=True)
    addresses = [int(match[1], 16) for match in re.finditer(
        rf"^([a-fA-F0-9]+) [tT] {re.escape(symbol)}$", symbols, re.M)]
    if len(addresses) != 1 or addresses[0] % 4:
        raise ValueError(f"expected one aligned text symbol {symbol!r}")
    start = addresses[0]
    text = {}
    for row in subprocess.check_output(["otool", "-t", executable], text=True).splitlines():
        fields = row.split()
        if fields and re.fullmatch("[a-f0-9]{16}", fields[0]):
            addr = int(fields[0], 16)
            if start - 16 <= addr < start + 68:
                for i, value in enumerate(fields[1:]):
                    text[addr + 4*i] = int(value, 16)
    return [text[start + 4*i] for i in range(17)]


def literal(words: list[int]) -> str:
    if any(type(w) is not int or not 0 <= w < 1 << 32 for w in words):
        raise ValueError("expected unsigned machine words")
    return "[ " + ", ".join(f"0x{w:08x}" for w in words) + " ]"


def certificate(name: str, words: list[int], constant: int, *, subtract: bool = False) -> str:
    """Insert after importing Accepted, Returns, validate, List, ℕ and refl.

    For subtraction import AcceptedSub, ReturnsSub and validateSub.
    This emits a proof obligation, not an acceptance verdict. Only successful
    AnTT checking of all declarations certifies a leaf.
    """
    if not re.fullmatch("[a-zA-Z][a-zA-Z0-9-]*", name):
        raise ValueError("expected a simple AnTT identifier")
    if type(constant) is not int or not 0 <= constant < 1 << 64:
        raise ValueError("expected an unsigned MIR literal")
    suffix = "Sub" if subtract else ""
    args = f"{constant} {name}-words"
    return f"""
abbrev pub {name}-words : List ℕ
{name}-words = {literal(words)}

pub {name}-accepted : Accepted{suffix} {args}
{name}-accepted = (refl, refl)

pub {name} : Returns{suffix} {args}
{name} = validate{suffix} {args} {name}-accepted
"""
