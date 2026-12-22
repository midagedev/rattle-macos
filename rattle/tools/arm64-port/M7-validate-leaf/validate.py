# SPDX-License-Identifier: Apache-2.0
"""Generate independent AnTT certificates from a MIR literal and linked word list."""
import re
import subprocess
from pathlib import Path


class Image:
    """Text and named addresses observed in one Mach-O executable."""

    def __init__(self, executable: Path):
        self.symbols = subprocess.check_output(["nm", "-n", executable], text=True)
        self.text = {}
        for row in subprocess.check_output(["otool", "-t", executable], text=True).splitlines():
            fields = row.split()
            if fields and re.fullmatch("[a-f0-9]{16}", fields[0]):
                addr = int(fields[0], 16)
                for i, value in enumerate(fields[1:]):
                    self.text[addr + 4*i] = int(value, 16)

    def address(self, symbol: str) -> int:
        addresses = [int(match[1], 16) for match in re.finditer(
            rf"^([a-fA-F0-9]+) [tT] {re.escape(symbol)}$", self.symbols, re.M)]
        if len(addresses) != 1 or addresses[0] % 4:
            raise ValueError(f"expected one aligned text symbol {symbol!r}")
        return addresses[0]

    def words(self, symbol: str) -> list[int]:
        start = self.address(symbol)
        return [self.text[start + 4*i] for i in range(17)]

    def trap(self, symbol: str) -> tuple[int, int, int]:
        target = self.address("_overflow")
        return self.address(symbol), target, self.text[target]


def linked_words(executable: Path, symbol: str) -> list[int]:
    """Read 17 little-endian instruction words starting at a Mach-O text symbol."""
    return Image(executable).words(symbol)


def literal(words: list[int]) -> str:
    if any(type(w) is not int or not 0 <= w < 1 << 32 for w in words):
        raise ValueError("expected unsigned machine words")
    return "[ " + ", ".join(f"0x{w:08x}" for w in words) + " ]"


def certificate(name: str, words: list[int], constant: int, *, subtract: bool = False,
                trap: tuple[int, int, int] | None = None) -> str:
    """Insert after importing Accepted, Returns, validate, List, ℕ and refl.

    For subtraction import AcceptedSub, ReturnsSub and validateSub.
    For traps import false, true, TrapAt, Traps and validateTrap.
    This emits a proof obligation, not an acceptance verdict. Only successful
    AnTT checking of all declarations certifies a leaf.
    """
    if not re.fullmatch("[a-zA-Z][a-zA-Z0-9-]*", name):
        raise ValueError("expected a simple AnTT identifier")
    if type(constant) is not int or not 0 <= constant < 1 << 64:
        raise ValueError("expected an unsigned MIR literal")
    suffix = "Sub" if subtract else ""
    args = f"{constant} {name}-words"
    proof = f"""
abbrev pub {name}-words : List ℕ
{name}-words = {literal(words)}

pub {name}-accepted : Accepted{suffix} {args}
{name}-accepted = (refl, refl)

pub {name} : Returns{suffix} {args}
{name} = validate{suffix} {args} {name}-accepted
"""
    if trap is None:
        return proof
    base, target, ins = trap
    if any(type(v) is not int or not 0 <= v < 1 << 64 for v in trap) or ins >= 1 << 32:
        raise ValueError("expected two addresses and an instruction")
    site = f"{base} {target} {ins}"
    op = "true" if subtract else "false"
    return proof + f"""
pub {name}-site : TrapAt {name}-words {site}
{name}-site = (refl, refl)

pub {name}-trap : Traps {name}-words {site}
{name}-trap = validateTrap {op} {args} {name}-accepted {site} {name}-site
"""
