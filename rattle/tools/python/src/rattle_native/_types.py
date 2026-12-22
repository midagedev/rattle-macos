# SPDX-License-Identifier: Apache-2.0
"""The types that cross the boundary, as rattle-build writes them in its bindings."""

import re
from typing import NamedTuple, Optional

INTEGERS = {name + str(bits): (bits // 8, name == "i") for name in "ui" for bits in (8, 16, 32, 64)}
INTEGERS["usize"] = (8, False)
INTEGERS["isize"] = (8, True)
FLOATS = {"f32": 4, "f64": 8}
SCALARS = frozenset(INTEGERS) | frozenset(FLOATS) | {"bool", "char"}


class Type(NamedTuple):
    """kind is unit, scalar, named, slice, ref, option (of a reference) or ptr."""

    kind: str
    name: str = ""
    mutable: bool = False
    # What a pointer points to, as text. Only a name or a scalar can be looked into.
    inner: Optional["Type"] = None


def parse(text):
    """Read one type. Anything that rattle-build doesn't write is an error."""
    text = text.strip()
    if text == "()":
        return Type("unit")
    if text in SCALARS:
        return Type("scalar", text)
    if text == "::core::ffi::c_void":
        return Type("void")
    if re.fullmatch(r"[^\W\d]\w*", text):
        return Type("named", text)
    if text.startswith("Option<&") and text.endswith(">"):
        ref = parse(text[7:-1])
        if ref.kind == "ref":
            return ref._replace(kind="option")
    for prefix, kind, mutable in (
        ("&mut ", "ref", True),
        ("&", "ref", False),
        ("*mut ", "ptr", True),
        ("*const ", "ptr", False),
    ):
        if text.startswith(prefix):
            rest = text[len(prefix) :]
            if kind == "ref" and rest.startswith("[") and rest.endswith("]"):
                kind, rest = "slice", rest[1:-1]
            inner = parse(rest)
            plain = inner.kind in ("scalar", "named")
            if plain or (kind == "ptr" and inner.kind in ("ptr", "ref", "option", "void")):
                return Type(kind, inner.name, mutable, inner)
    raise ValueError(f"unsupported type `{text}`")
