# SPDX-License-Identifier: Apache-2.0
"""Read the exports from rattle_bindings.rs and write a Python module and its stub.

rattle-build makes that file from the source and checks its names against the linked object. The
raw declarations and the wrappers in it are compared here. A line that isn't in rattle-build's
form is an error, so no signature is guessed.
"""

import keyword
import re
from typing import Dict, List, NamedTuple, Optional, Tuple

from . import _types

FREE_WORDS = ("free", "drop", "destroy", "delete", "close", "release")


class BindingError(ValueError):
    """The crate's exports can't be bound to Python."""


class Function(NamedTuple):
    name: str
    symbol: str
    params: Tuple[Tuple[str, str], ...]
    result: str
    doc: str


class Struct(NamedTuple):
    name: str
    fields: Tuple[Tuple[str, str], ...]
    doc: str


class Bindings(NamedTuple):
    structs: List[Struct]
    opaques: List[str]
    constants: List[Tuple[str, str, int]]
    functions: List[Function]


_FN = re.compile(r"pub (?:unsafe )?fn (\w+)\((.*)\)(?: -> (.+))?")


def _params(text, where):
    params = []
    for part in filter(None, text.split(", ")):
        name, colon, ty = part.partition(": ")
        if not colon or not name.isidentifier():
            raise BindingError(f"{where}: can't read the parameter `{part}`")
        params.append((name, ty))
    return tuple(params)


def _raw(params):
    """The C parameters that the wrapper's parameters stand for."""
    out = []
    for name, ty in params:
        if ty.startswith(("&[", "&mut [")):
            pointer = "*mut " if ty.startswith("&mut") else "*const "
            out.append((name + "_ptr", pointer + ty[ty.index("[") + 1 : -1]))
            out.append((name + "_len", "usize"))
        else:
            out.append((name, ty))
    return tuple(out)


def _doc(lines):
    """The crate's own words, with rattle-build's notes for Rust taken out."""
    text = "\n".join(lines)
    text = text.partition("\n# Safety\n")[0]
    text = text.replace("```text\n", "").replace("```", "")
    return "\n".join(line.rstrip() for line in text.strip().splitlines())


def read(text):
    """The exports of every crate in a rattle_bindings.rs."""
    out = Bindings([], [], [], [])
    lines = text.splitlines()
    inside = False
    raw: Dict[str, tuple] = {}
    docs: List[str] = []
    symbol: Optional[str] = None
    at = 0
    while at < len(lines):
        line = lines[at]
        at += 1
        if not inside:
            inside = line.startswith("pub mod ") and line != "pub mod rattle_runtime {"
            if line == "pub mod rattle_runtime {":
                break
            docs = []
            continue
        body = line.strip()
        if line == "}":
            if raw:
                raise BindingError(f"no wrapper for {', '.join(sorted(raw))}")
            inside = False
        elif body.startswith("///"):
            docs.append(body[4:])
            continue
        elif body.startswith("#[link_name = "):
            symbol = body.split('"')[1]
            continue
        elif body.startswith("#["):
            continue
        elif line.startswith("            pub fn "):
            match = _FN.fullmatch(body.rstrip(";"))
            if not match:
                raise BindingError(f"can't read `{body}`")
            name, params, result = match.groups()
            raw[name] = (symbol or name, _params(params, name), result or "()")
            symbol = None
        elif line.startswith("    pub struct "):
            name = body.split()[2]
            fields = []
            while lines[at].strip() != "}":
                field = lines[at].strip()
                at += 1
                if field.startswith("///"):
                    continue
                match = re.fullmatch(r"(?:pub )?(\w+): (.+),", field)
                if not match:
                    raise BindingError(f"struct {name}: can't read `{field}`")
                fields.append(match.groups())
            at += 1
            if fields and fields[0][0] == "_opaque":
                out.opaques.append(name)
            else:
                out.structs.append(Struct(name, tuple(fields), _doc(docs)))
        elif line.startswith("    pub const "):
            match = re.fullmatch(r"pub const (\w+): (\w+) = (\w+);", body)
            if not match:
                raise BindingError(f"can't read `{body}`")
            # Rust allows leading zeros, and int(..., 0) doesn't.
            digits = match.group(3)
            value = int(digits, 0) if digits[:2] in ("0x", "0b") else int(digits)
            out.constants.append((match.group(1), match.group(2), value))
        elif line.startswith(("    pub fn ", "    pub unsafe fn ")):
            match = _FN.fullmatch(body[: -len(" {")])
            if not match or match.group(1) not in raw:
                raise BindingError(f"can't read `{body}`")
            name, params, result = match.groups()
            params, result = _params(params, name), result or "()"
            symbol_name, raw_params, raw_result = raw.pop(name)
            if _raw(params) != raw_params or result != raw_result:
                raise BindingError(f"{name}: the wrapper and the declaration differ")
            out.functions.append(Function(name, symbol_name, params, result, _doc(docs)))
            while lines[at] != "    }":
                at += 1
            at += 1
        elif line.startswith("    pub mod ffi {"):
            pass
        elif body not in ("", "}", "use super::*;", 'unsafe extern "C" {'):
            raise BindingError(f"can't read `{body}`")
        docs = []
    if inside or raw:
        raise BindingError("the bindings end too early")
    return out


# --------------------------------------------------------------------------------------- checking


def _safe(name):
    return name + "_" if keyword.iskeyword(name) else name


def _check(bindings, free):
    """Each type has a Python form and each name is used once. Returns the free functions."""
    names = [s.name for s in bindings.structs] + list(bindings.opaques)
    names += [c[0] for c in bindings.constants] + [f.name for f in bindings.functions]
    for name in names:
        if names.count(name) > 1:
            raise BindingError(f"`{name}` is defined twice: a Python module has one namespace")
        if name.startswith("_"):
            raise BindingError(f"`{name}` starts with an underscore, which the module keeps")
    known = {s.name for s in bindings.structs} | set(bindings.opaques)

    def usable(text, where):
        try:
            ty = _types.parse(text)
        except ValueError as error:
            raise BindingError(f"{where}: {error}") from None
        end = ty
        while end.inner:
            end = end.inner
        if end.kind == "named" and end.name not in known:
            raise BindingError(f"{where}: `{end.name}` is not in the bindings")
        if ty.kind == "slice" and ty.mutable and ty.name == "char":
            raise BindingError(f"{where}: `&mut [char]` has no Python form")
        return ty

    for struct in bindings.structs:
        for field, ty in struct.fields:
            usable(ty, f"{struct.name}.{field}")
    releases: Dict[str, List[str]] = {name: [] for name in bindings.opaques}
    for function in bindings.functions:
        parsed = [usable(ty, f"{function.name}, `{p}`") for p, ty in function.params]
        usable(function.result, f"{function.name}, its result")
        if len(parsed) == 1 and function.result == "()":
            ty = parsed[0]
            if ty.kind == "ptr" and ty.mutable and ty.inner.kind == "named":
                if ty.name in releases:
                    releases[ty.name].append(function.name)
    chosen = {}
    for name, candidates in releases.items():
        if name in free:
            if free[name] not in candidates:
                raise BindingError(
                    f"free: `{free[name]}` is not an export `fn(*mut {name})` with no result"
                )
            chosen[name] = free[name]
            continue
        likely = [c for c in candidates if c.rsplit("_", 1)[-1] in FREE_WORDS]
        if len(likely) > 1:
            raise BindingError(
                f"several functions could free a {name} ({', '.join(likely)}): name one with free="
            )
        if likely:
            chosen[name] = likely[0]
    for name in free:
        if name not in releases:
            raise BindingError(f"free: the crate exports no handle `{name}`")
    return chosen


# ---------------------------------------------------------------------------------------- writing

NOT_PROVED = (
    "Not proved in this build. Unproved Rattle code checks no index and no overflow at run time."
)
PROVED = (
    "rattle-prove checked the crate's MIR in this build. The machine code, the dylib and this "
    "module are not proved."
)


def _function_doc(function, proved):
    return f"{function.doc}\n\n{PROVED if proved else NOT_PROVED}"


def module(crate, dylib, bindings, *, version, proved=False, free=None):
    """The generated module's text."""
    chosen = _check(bindings, free or {})
    freeing = {function: handle for handle, function in chosen.items()}
    out = [
        f"# Generated by rattle-native {version} from the Rattle crate {crate}. Do not edit.",
        repr(f"The exports of the Rattle crate `{crate}`.\n\n{PROVED if proved else NOT_PROVED}\n"),
        "from rattle_native import _runtime",
        "",
        f"_library = _runtime.Library(__file__, {dylib!r}, __name__, format=1)",
        f"__rattle__ = {{'crate': {crate!r}, 'proved': {proved!r}, 'generator': {version!r}}}",
        "",
    ]
    names = []
    for struct in _ordered(bindings.structs):
        fields = tuple((_safe(f), ty) for f, ty in struct.fields)
        out.append(f"{struct.name} = _library.struct({struct.name!r}, {fields!r}, {struct.doc!r})")
        names.append(struct.name)
    for name in bindings.opaques:
        out.append(f"{name} = _library.handle({name!r}, {_symbol(bindings, chosen.get(name))!r})")
        names.append(name)
    for name, _, value in bindings.constants:
        out.append(f"{name} = {value}")
        names.append(name)
    for function in bindings.functions:
        params = tuple((_safe(p), ty) for p, ty in function.params)
        doc = _function_doc(function, proved)
        if function.name in freeing:
            out.append(
                f"{_safe(function.name)} = _library.freeing("
                f"{function.name!r}, {freeing[function.name]}, {params[0][0]!r}, {doc!r})"
            )
        else:
            out.append(
                f"{_safe(function.name)} = _library.function("
                f"{function.name!r}, {function.symbol!r}, {params!r}, {function.result!r}, {doc!r})"
            )
        names.append(_safe(function.name))
    out += ["", f"__all__ = {names!r}", ""]
    return "\n".join(out)


def _symbol(bindings, function):
    return next((f.symbol for f in bindings.functions if f.name == function), None)


def _ordered(structs):
    """A struct after the ones that it holds by value."""
    left, done = {s.name: s for s in structs}, []

    def add(struct):
        left.pop(struct.name)
        for _, ty in struct.fields:
            if ty in left:
                add(left[ty])
        done.append(struct)

    while left:
        add(next(iter(left.values())))
    return done


_PYTHON = {**{n: "_t.SupportsIndex" for n in _types.INTEGERS}, "bool": "bool", "char": "str"}
_PYTHON.update({n: "_t.Union[_t.SupportsFloat, _t.SupportsIndex]" for n in _types.FLOATS})
_RESULT = {**{n: "int" for n in _types.INTEGERS}, "bool": "bool", "char": "str"}
_RESULT.update({n: "float" for n in _types.FLOATS})
_BOX = {"usize": "c_size_t", "isize": "c_ssize_t", "bool": "c_bool", "char": "c_uint32"}
_BOX.update({n: f"c_{'u' if n[0] == 'u' else ''}int{n[1:]}" for n in ("u8", "u16", "u32", "u64")})
_BOX.update({n: f"c_int{n[1:]}" for n in ("i8", "i16", "i32", "i64")})
_BOX.update({"f32": "c_float", "f64": "c_double"})


def _hint(text, opaques, result=False):
    ty = _types.parse(text)
    scalar = ty.name in _types.SCALARS
    if ty.kind == "unit":
        return "None"
    if ty.kind == "scalar":
        return (_RESULT if result else _PYTHON)[ty.name]
    if ty.kind == "named":
        return ty.name
    if ty.kind == "slice":
        if ty.name == "char":
            return "str"
        if scalar:
            return "_t.Any"
        array = f"_c.Array[{ty.name}]"
        return array if ty.mutable else f"_t.Union[{array}, _t.Sequence[{ty.name}]]"
    if ty.kind == "ptr":
        if ty.inner.kind == "named" and ty.name in opaques:
            if result and ty.mutable:
                return f"_t.Optional[{ty.name}]"
            if not result and not ty.mutable:
                return f"_t.Union[{ty.name}, int, None]"
        return "_t.Optional[int]"
    hint = ty.name
    if scalar:
        hint = f"_c.{_BOX[ty.name]}" if ty.mutable else _PYTHON[ty.name]
    return f"_t.Optional[{hint}]" if ty.kind == "option" else hint


def stub(crate, bindings, *, version, proved=False, free=None):
    """The generated module's .pyi."""
    chosen = _check(bindings, free or {})
    freeing = {function: handle for handle, function in chosen.items()}
    out = [
        f"# Generated by rattle-native {version} from the Rattle crate {crate}. Do not edit.",
        "import ctypes as _c",
        "import typing as _t",
        "",
        "from rattle_native import Handle as _Handle, Struct as _Struct",
        "",
        "# `_t.Any` below is an object with the buffer protocol. Its items are checked at run time.",
        "__rattle__: _t.Dict[str, _t.Any]",
        "",
    ]
    opaques = set(bindings.opaques)
    for struct in _ordered(bindings.structs):
        out.append(f"class {struct.name}(_Struct):")
        arguments = "".join(f", {_safe(f)}: {_hint(ty, opaques)} = ..." for f, ty in struct.fields)
        for field, ty in struct.fields:
            out.append(f"    {_safe(field)}: {_hint(ty, opaques, result=True)}")
        out += [f"    def __init__(self{arguments}) -> None: ...", ""]
    for name in bindings.opaques:
        out += [f"class {name}(_Handle): ...", ""]
    out += [f"{name}: int" for name, _, _ in bindings.constants]
    for function in bindings.functions:
        params = []
        for p, ty in function.params:
            hint = freeing.get(function.name) or _hint(ty, opaques)
            params.append(f"{_safe(p)}: {hint}")
        result = _hint(function.result, opaques, result=True)
        out.append(f"def {_safe(function.name)}({', '.join(params)}) -> {result}: ...")
    out.append("")
    return "\n".join(out)
