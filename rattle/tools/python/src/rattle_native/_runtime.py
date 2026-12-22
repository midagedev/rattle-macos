# SPDX-License-Identifier: Apache-2.0
"""Load a dylib that library.sh made and call it with checked arguments.

Generated modules use this file. It needs neither the compiler nor a third-party package.
The checks keep Python values inside the declared types. They don't prove anything.
"""

import ctypes
import inspect
import math
import operator
import os
import re
import sys
import threading
import weakref

from . import _types

FORMAT = 1
NEW, STARTING, READY, FAILED, FORKED = range(5)

_natives = {}
_natives_lock = threading.Lock()


class RattleError(RuntimeError):
    """The library can't be used: it didn't start, or this process is a fork."""


class RattlePanic(RattleError):
    """Rattle code panicked, and its library can't be used again in this process.

    The call that panicked raises this with the panic's message, if it printed one. Then `refused`
    is false. Every later call into the library raises it too, with `refused` true. The library's
    memory, locks and threads stay as the panic left them. Other libraries go on working.
    """

    refused = False


class RattleCrashed(RattleError):
    """Only from an isolated module: the worker process ended, or was killed after a timeout.

    `signal` is the signal's number or None, `exitcode` is the exit code or None, and `timed_out` is
    true after a timeout. The call may have done a part of its work, and nothing repeats it. The next
    call starts a new worker.
    """

    signal = None
    exitcode = None
    timed_out = False


# The outcomes that catch.c gives.
PANICKED, REFUSED, GAVE_UP = 1, 2, 3
_FOLDER = re.compile(r"/\S*/rattle-native-\w+/crates/")


class _Native:
    """One loaded dylib and its runtime. Every module over the same file shares it."""

    def __init__(self, path):
        self.path = path
        self.dll = ctypes.CDLL(path)
        self.start = self.dll["rattle_library_init"]
        self.start.argtypes = ()
        self.start.restype = ctypes.c_int
        self.catches = hasattr(self.dll, "rattle_catch_outcome")
        self.poisoned = b"\0"
        if self.catches:
            # The first byte of an int in the library. It isn't zero once a call has panicked.
            flag = ctypes.c_uint8.in_dll(self.dll, "rattle_catch_poisoned")
            self.poisoned = memoryview(flag).cast("B")
            self.outcome = self.dll["rattle_catch_outcome"]
            self.outcome.argtypes = (ctypes.c_char_p, ctypes.c_size_t)
            self.outcome.restype = ctypes.c_int
        self.panic = ""
        self.kept = []
        self.lock = threading.Lock()
        self.state = NEW
        self.status = 0
        self.live = set()

    def ready(self):
        """Start the runtime once. Later calls return at once."""
        if self.state == READY:
            return
        with self.lock:
            if self.state == NEW:
                self.state = STARTING
                self.status = self.start()
                self.state = FAILED if self.status else READY
            if self.state == FAILED:
                raise RattleError(
                    f"{self.path}: the Rattle runtime didn't start: {os.strerror(self.status)}"
                )
            if self.state == FORKED:
                raise RattleError(
                    f"{self.path}: the Rattle runtime was started before this process was forked, "
                    "and its threads are not in the child. Use the multiprocessing start method "
                    "'spawn', or make the first call after the fork."
                )

    def export(self, symbol):
        """An export, or its stub, which comes back if the export panics."""
        return self.dll["rattle_catch_call_" + symbol if self.catches else symbol]

    def refuse(self):
        """Raise for a call that can't be made any more."""
        error = RattlePanic(
            f"{os.path.basename(self.path)} can't be used after an earlier panic"
            + (f": {self.panic}" if self.panic else "")
        )
        error.refused = True
        raise error

    def ask(self, frame=None):
        """After a call that left the library poisoned: raise, unless this call ended normally."""
        text = ctypes.create_string_buffer(4097)
        outcome = self.outcome(text, len(text))
        if not outcome:
            return
        if frame and outcome != REFUSED:
            # Threads of the library may still use what the call borrowed, so it is never released.
            frame.kept = True
            self.kept.append(frame)
        if outcome != PANICKED:
            self.refuse()
        message = _FOLDER.sub("", text.value.decode(errors="replace").strip())
        self.panic = message or "it panicked without a message"
        raise RattlePanic(self.panic)


def _after_fork():
    global _natives_lock
    _natives_lock = threading.Lock()
    for native in list(_natives.values()):
        native.lock = threading.Lock()
        if native.state in (STARTING, READY):
            native.state = FORKED


os.register_at_fork(after_in_child=_after_fork)


def _open(path):
    path = os.path.realpath(path)
    with _natives_lock:
        if path not in _natives:
            _natives[path] = _Native(path)
        return _natives[path]


# ---------------------------------------------------------------------------------------- buffers


class _PyBuffer(ctypes.Structure):
    _fields_ = [
        ("buf", ctypes.c_void_p),
        ("obj", ctypes.c_void_p),
        ("len", ctypes.c_ssize_t),
        ("itemsize", ctypes.c_ssize_t),
        ("readonly", ctypes.c_int),
        ("ndim", ctypes.c_int),
        ("format", ctypes.c_char_p),
        ("shape", ctypes.c_void_p),
        ("strides", ctypes.c_void_p),
        ("suboffsets", ctypes.c_void_p),
        ("internal", ctypes.c_void_p),
    ]


_get_buffer = ctypes.pythonapi["PyObject_GetBuffer"]
_get_buffer.argtypes = (ctypes.py_object, ctypes.POINTER(_PyBuffer), ctypes.c_int)
_get_buffer.restype = ctypes.c_int
_release_buffer = ctypes.pythonapi["PyBuffer_Release"]
_release_buffer.argtypes = (ctypes.POINTER(_PyBuffer),)
_release_buffer.restype = None

# A slice's pointer is aligned and not null even when it is empty.
_EMPTY = (ctypes.c_uint64 * 2)()
_EMPTY_ADDRESS = (ctypes.addressof(_EMPTY) + 15) & ~15


class _Frame:
    """What one call borrows, until it returns."""

    __slots__ = ("regions", "owned", "buffers", "keep", "kept")

    def __init__(self):
        self.regions = []
        self.owned = []
        self.buffers = []
        self.keep = []
        self.kept = False

    def buffer(self, view, mutable):
        held = _PyBuffer()
        _get_buffer(view, held, 1 if mutable else 0)
        self.buffers.append((held, view))
        return held.buf or 0

    def region(self, address, size, mutable):
        if not size:
            return
        for start, end, other in self.regions:
            if (mutable or other) and address < end and start < address + size:
                raise ValueError(
                    "it shares memory with another argument, and one of the two is mutable"
                )
        self.regions.append((address, address + size, mutable))

    def handle(self, owned, mutable):
        for other, exclusive in self.owned:
            if other is owned and (mutable or exclusive):
                raise ValueError(
                    "it is the same handle as another argument, and one of the two is mutable"
                )
        self.owned.append((owned, mutable))

    def release(self):
        if self.kept:
            return
        for held, view in self.buffers:
            _release_buffer(held)
            view.release()


# --------------------------------------------------------------------------------------- scalars


def _kind(value):
    return type(value).__name__


_REFUSALS = (OverflowError, BufferError, TypeError, ValueError)


def _named(where, error):
    """The same kind of error, with the name of the argument or field in front."""
    kind = next(k for k in _REFUSALS if isinstance(error, k))
    return kind(f"{where}: {error}")


def _integer(name):
    size, signed = _types.INTEGERS[name]
    low = -(1 << (8 * size - 1)) if signed else 0
    high = (1 << (8 * size - signed)) - 1

    def convert(value):
        try:
            number = operator.index(value)
        except TypeError:
            raise TypeError(f"expected an int for {name}, not {_kind(value)}") from None
        if not low <= number <= high:
            raise OverflowError(f"{number} is out of range for {name} ({low} to {high})")
        return number

    return convert


def _float(name):
    ctype = ctypes.c_float if name == "f32" else ctypes.c_double

    def convert(value):
        if isinstance(value, (str, bytes, bytearray)) or not (
            hasattr(value, "__float__") or hasattr(value, "__index__")
        ):
            raise TypeError(f"expected a float for {name}, not {_kind(value)}")
        number = float(value)
        if math.isinf(ctype(number).value) and not math.isinf(number):
            raise OverflowError(f"{number} is out of range for {name}")
        return number

    return convert


def _bool(value):
    if isinstance(value, bool):
        return value
    if type(value).__module__ == "numpy" and _kind(value) in ("bool", "bool_"):
        return bool(value)
    raise TypeError(f"expected a bool, not {_kind(value)}")


def _is_char(code):
    return code < 0xD800 or 0xE000 <= code < 0x110000


def _char(value):
    if not isinstance(value, str) or len(value) != 1:
        raise TypeError("expected a string of one character for char")
    if not _is_char(ord(value)):
        raise ValueError("a surrogate is not a char")
    return ord(value)


_CTYPES = {
    "u8": ctypes.c_uint8,
    "u16": ctypes.c_uint16,
    "u32": ctypes.c_uint32,
    "u64": ctypes.c_uint64,
    "usize": ctypes.c_size_t,
    "i8": ctypes.c_int8,
    "i16": ctypes.c_int16,
    "i32": ctypes.c_int32,
    "i64": ctypes.c_int64,
    "isize": ctypes.c_ssize_t,
    "f32": ctypes.c_float,
    "f64": ctypes.c_double,
    "bool": ctypes.c_bool,
    "char": ctypes.c_uint32,
}
_CONVERT = {name: _integer(name) for name in _types.INTEGERS}
_CONVERT.update({name: _float(name) for name in _types.FLOATS})
_CONVERT.update({"bool": _bool, "char": _char})


def _address(value):
    """A raw pointer. Nobody checks what it points to."""
    if value is None:
        return None
    if isinstance(value, Handle):
        raise TypeError("a raw pointer takes an address: use the handle's release() or address")
    try:
        number = operator.index(value)
    except TypeError:
        raise TypeError(
            f"expected an address (an int) or None for a raw pointer, not {_kind(value)}"
        ) from None
    if not 0 <= number < 1 << 64:
        raise OverflowError(f"{number} is not an address")
    return number


# --------------------------------------------------------------------------- structs and handles


class Struct(ctypes.Structure):
    """A `#[repr(C)]` struct. Setting a field checks its range."""

    __slots__ = ()
    _rattle_fields = ()

    def __init__(self, *args, **kwargs):
        super().__init__()
        names = self._rattle_fields
        if len(args) > len(names):
            raise TypeError(f"{type(self).__name__} has {len(names)} fields, not {len(args)}")
        for name, value in zip(names, args):
            if name in kwargs:
                raise TypeError(f"{type(self).__name__}: two values for {name!r}")
            setattr(self, name, value)
        for name, value in kwargs.items():
            if name not in names:
                raise TypeError(f"{type(self).__name__} has no field {name!r}")
            setattr(self, name, value)

    def __repr__(self):
        fields = ", ".join(f"{n}={getattr(self, n)!r}" for n in self._rattle_fields)
        return f"{type(self).__name__}({fields})"

    def __eq__(self, other):
        if type(other) is not type(self):
            return NotImplemented
        return all(getattr(self, n) == getattr(other, n) for n in self._rattle_fields)

    __hash__ = None


def _field(struct, name, ty, ctype):
    slot = "_c_" + name
    if ty.kind == "named":

        def convert(value):
            if type(value) is not ctype:
                raise TypeError(f"expected a {ctype.__name__}, not {_kind(value)}")
            return value

    else:
        convert = _CONVERT[ty.name] if ty.kind == "scalar" else _address

    def get(self):
        value = getattr(self, slot)
        return chr(value) if ty.name == "char" and ty.kind == "scalar" else value

    def put(self, value):
        try:
            value = convert(value)
        except _REFUSALS as error:
            raise _named(f"{struct}.{name}", error) from None
        setattr(self, slot, value)

    return property(get, put)


class _Owned:
    """A handle's pointer, apart from the handle so that a finalizer can hold it."""

    __slots__ = ("native", "address", "free", "lock", "busy")

    def __init__(self, native, address, free):
        self.native = native
        self.address = address
        self.free = free
        self.lock = threading.RLock()
        self.busy = False

    def take(self):
        """The pointer, once. Zero after that."""
        # In a fork, the lock may be held by a thread that is gone. After a panic, its holder may be
        # stuck in the library. Neither can free the value.
        if self.native.state != READY or self.native.poisoned[0]:
            self.address = 0
            return 0
        with self.lock:
            if self.busy:
                raise RuntimeError("this thread is inside a call that uses the handle")
            address, self.address = self.address, 0
        if address:
            with self.native.lock:
                self.native.live.discard(address)
        return address

    def dispose(self):
        address = self.take() if self.free else 0
        if address:
            self.free(address)
            if self.native.poisoned[0]:
                self.native.ask()


class Handle:
    """A Rattle value behind a pointer, owned by this object and freed once.

    close(), the end of a `with` block and garbage collection all free it. Calls that use one
    handle run one at a time. A process that exits doesn't free what is left.
    """

    __slots__ = ("_owned", "_finalizer", "__weakref__")
    _free = None

    def __init__(self):
        raise TypeError(f"a {type(self).__name__} comes from one of the library's functions")

    @classmethod
    def _adopt(cls, native, address):
        if cls._free:
            with native.lock:
                if address in native.live:
                    raise RuntimeError(
                        f"the library returned a {cls.__name__} that another handle already owns"
                    )
                native.live.add(address)
        self = object.__new__(cls)
        self._owned = _Owned(native, address, cls._free)
        self._finalizer = weakref.finalize(self, self._owned.dispose)
        self._finalizer.atexit = False
        return self

    @property
    def closed(self):
        return not self._owned.address

    @property
    def address(self):
        """The raw pointer. The handle still owns it."""
        if not self._owned.address:
            raise ValueError(f"the {type(self).__name__} is closed")
        if self._owned.native.poisoned[0]:
            self._owned.native.refuse()
        return self._owned.address

    def close(self):
        """Free the value now. A second call does nothing, and neither does one after a panic."""
        if self._free is None:
            raise TypeError(f"no function that frees a {type(self).__name__} is known")
        self._owned.dispose()

    def release(self):
        """Give up ownership and return the raw pointer. Nothing frees it after this."""
        self.address
        address = self._owned.take()
        if not address:
            raise ValueError(f"the {type(self).__name__} is closed")
        self._finalizer.detach()
        return address

    def __enter__(self):
        self.address
        return self

    def __exit__(self, *exc):
        if self._free is not None:
            self.close()

    def __repr__(self):
        state = "closed" if self.closed else "open"
        return f"<{type(self).__name__} handle, {state}>"

    def __reduce__(self):
        raise TypeError(f"a {type(self).__name__} handle can't be pickled or copied")


# ----------------------------------------------------------------------------------------- slices


def _same_format(code, itemsize, name):
    if name == "bool":
        return code == "?" and itemsize == 1
    if name in _types.FLOATS:
        return code in "fd" and itemsize == _types.FLOATS[name]
    size, signed = _types.INTEGERS[name]
    return code in ("bhilqn" if signed else "BHILQN") and itemsize == size


def _scalar_slice(name, mutable):
    align = ctypes.alignment(_CTYPES[name])

    def convert(value, frame):
        try:
            view = memoryview(value)
        except TypeError:
            hint = ". Use str.encode()" if isinstance(value, str) else ""
            raise TypeError(
                f"expected a buffer of {name}, such as bytes or array.array, not {_kind(value)}{hint}"
            ) from None
        code = view.format
        order = code[0] if code[:1] in tuple("@=<>!") else ""
        code = code[len(order) :]
        if (
            len(code) != 1
            or (order in tuple(">!") and view.itemsize > 1)
            or not _same_format(code, view.itemsize, name)
        ):
            raise TypeError(
                f"expected a buffer of {name}, but the items have format {view.format!r} "
                f"and {view.itemsize} bytes"
            )
        if view.ndim != 1:
            raise BufferError(f"expected one dimension, not {view.ndim}")
        if not view.contiguous:
            raise BufferError("the buffer is not contiguous: copy it first")
        if mutable and view.readonly:
            raise BufferError("the function writes to this buffer, and it is read-only")
        count = view.shape[0]
        if not count:
            return _EMPTY_ADDRESS, 0
        if name == "bool" and view.tobytes().strip(b"\0\1"):
            raise ValueError("a bool in the buffer is neither 0 nor 1")
        address = frame.buffer(view, mutable)
        if address % align:
            raise BufferError(f"the buffer is not aligned to {align} bytes: copy it first")
        frame.region(address, view.nbytes, mutable)
        return address, count

    return convert


def _char_slice(value, frame):
    if not isinstance(value, str):
        raise TypeError(f"expected a str for a slice of char, not {_kind(value)}")
    if not value:
        return _EMPTY_ADDRESS, 0
    if any("\ud800" <= c <= "\udfff" for c in value):
        raise ValueError("a surrogate is not a char")
    codes = (ctypes.c_uint32 * len(value)).from_buffer_copy(value.encode("utf-32-le"))
    frame.keep.append(codes)
    return ctypes.addressof(codes), len(value)


def _struct_slice(cls, mutable):
    name = cls.__name__

    def convert(value, frame):
        if not isinstance(value, ctypes.Array):
            if mutable or not isinstance(value, (list, tuple)):
                also = "" if mutable else f", or a list of {name},"
                raise TypeError(f"expected an array ({name} * n)(){also} not {_kind(value)}")
            if any(type(item) is not cls for item in value):
                raise TypeError(f"expected only {name} in the list")
            value = (cls * len(value))(*value)
        elif value._type_ is not cls:
            raise TypeError(f"expected an array of {name}, not of {value._type_.__name__}")
        if not len(value):
            return _EMPTY_ADDRESS, 0
        frame.keep.append(value)
        address = ctypes.addressof(value)
        frame.region(address, ctypes.sizeof(value), mutable)
        return address, len(value)

    return convert


# ------------------------------------------------------------------------------------- references


def _scalar_ref(name, mutable):
    ctype, check = _CTYPES[name], _CONVERT[name]

    def convert(value, frame):
        if mutable:
            if not isinstance(value, ctype):
                raise TypeError(
                    f"expected a {ctype.__name__} from ctypes, which the function writes to, "
                    f"not {_kind(value)}"
                )
            if name == "bool" and bytes(value) not in (b"\0", b"\1"):
                raise ValueError("the bool is neither 0 nor 1")
            if name == "char" and not _is_char(value.value):
                raise ValueError(f"{value.value:#x} is not a char")
            box = value
        else:
            box = ctype(check(value))
        frame.keep.append(box)
        frame.region(ctypes.addressof(box), ctypes.sizeof(box), mutable)
        return ctypes.addressof(box)

    return convert


def _struct_ref(cls, mutable):
    def convert(value, frame):
        if type(value) is not cls:
            raise TypeError(f"expected a {cls.__name__}, not {_kind(value)}")
        frame.keep.append(value)
        frame.region(ctypes.addressof(value), ctypes.sizeof(value), mutable)
        return ctypes.addressof(value)

    return convert


def _handle_ref(cls, mutable):
    def convert(value, frame):
        if type(value) is not cls:
            raise TypeError(f"expected a {cls.__name__} handle, not {_kind(value)}")
        frame.handle(value._owned, mutable)
        return value._owned

    return convert


# ---------------------------------------------------------------------------------------- library


def _is_isolated(module):
    """Whether this module's calls go to a worker process. A module asks once, when it is loaded."""
    names = os.environ.get("RATTLE_NATIVE_ISOLATED", "").replace(" ", "")
    isolation = sys.modules.get("rattle_native._isolation")
    return names == "1" or module in names.split(",") or bool(isolation and isolation.wants(module))


def binder(name, names):
    """A function that puts a call's arguments in order."""

    def bind(args, kwargs):
        if len(args) > len(names):
            raise TypeError(f"{name}() takes {len(names)} arguments, not {len(args)}")
        values = list(args)
        for missing in names[len(args) :]:
            if missing not in kwargs:
                raise TypeError(f"{name}() needs the argument {missing!r}")
            values.append(kwargs.pop(missing))
        if kwargs:
            raise TypeError(f"{name}() got an unexpected argument {next(iter(kwargs))!r}")
        return values

    return bind


class Library:
    """The start of a generated module: it opens the dylib beside the module's file.

    The Rattle runtime starts at the first call, not here.
    """

    def __new__(cls, module_file, dylib, module, format=FORMAT):
        if cls is Library and _is_isolated(module):
            from ._isolation import IsolatedLibrary as cls
        return object.__new__(cls)

    def __init__(self, module_file, dylib, module, format=FORMAT):
        if format > FORMAT:
            raise ImportError(
                f"{module_file} was made by a newer rattle-native: "
                "run `pip install --upgrade rattle-native`"
            )
        self.module = module
        self.module_file = os.path.abspath(module_file)
        self.native = self._connect(os.path.join(os.path.dirname(self.module_file), dylib))
        self.types = {}

    _connect = staticmethod(_open)

    def struct(self, name, fields, doc=""):
        layout, namespace = [], {"__doc__": doc or None, "__module__": self.module, "__slots__": ()}
        for field, text in fields:
            ty = _types.parse(text)
            if ty.kind == "named":
                ctype = self.types[ty.name]
            else:
                ctype = _CTYPES[ty.name] if ty.kind == "scalar" else ctypes.c_void_p
            layout.append(("_c_" + field, ctype))
            namespace[field] = _field(name, field, ty, ctype)
        namespace["_fields_"] = layout
        namespace["_rattle_fields"] = tuple(field for field, _ in fields)
        self.types[name] = type(Struct)(name, (Struct,), namespace)
        return self.types[name]

    def handle(self, name, free=None, doc=""):
        release = None
        if free:
            release = self.native.export(free)
            release.argtypes = (ctypes.c_void_p,)
            release.restype = None
            # A plain function would become a method.
            release = staticmethod(release)
        namespace = {"__doc__": doc or None, "__module__": self.module, "__slots__": ()}
        namespace["_free"] = release
        cls = type(name, (Handle,), namespace)
        self.types[name] = cls
        return cls

    def _parameter(self, ty):
        """(ctypes types, converter, whether the converter takes the frame)"""
        if ty.kind == "scalar":
            return [_CTYPES[ty.name]], _CONVERT[ty.name], False
        cls = self.types.get(ty.name)
        opaque = cls is not None and issubclass(cls, Handle)
        if ty.kind == "named":

            def value(item):
                if type(item) is not cls:
                    raise TypeError(f"expected a {cls.__name__}, not {_kind(item)}")
                return item

            return [cls], value, False
        if ty.kind == "slice":
            if cls:
                convert = _struct_slice(cls, ty.mutable)
            elif ty.name == "char":
                if ty.mutable:
                    raise NotImplementedError("`&mut [char]` has no Python form")
                convert = _char_slice
            else:
                convert = _scalar_slice(ty.name, ty.mutable)
            return [ctypes.c_void_p, ctypes.c_size_t], convert, True
        if ty.kind == "ptr":
            if opaque and not ty.mutable and ty.inner.kind == "named":
                borrow = _handle_ref(cls, False)

                def pointer(item, frame):
                    return borrow(item, frame) if isinstance(item, Handle) else _address(item)

                return [ctypes.c_void_p], pointer, True
            return [ctypes.c_void_p], _address, False
        if opaque:
            convert = _handle_ref(cls, ty.mutable)
        elif cls:
            convert = _struct_ref(cls, ty.mutable)
        else:
            convert = _scalar_ref(ty.name, ty.mutable)
        if ty.kind == "option":
            some = convert

            def convert(item, frame):
                return None if item is None else some(item, frame)

        return [ctypes.c_void_p], convert, True

    def _result(self, ty):
        """(ctypes type, converter or None)"""
        native = self.native
        if ty.kind == "unit":
            return None, None
        if ty.kind == "scalar":
            return _CTYPES[ty.name], chr if ty.name == "char" else None
        if ty.kind == "named":
            return self.types[ty.name], None
        cls = self.types.get(ty.name)
        if ty.mutable and ty.inner.kind == "named" and issubclass(cls, Handle):
            return ctypes.c_void_p, lambda a: cls._adopt(native, a) if a else None
        return ctypes.c_void_p, None

    def function(self, name, symbol, params, result, doc=""):
        native = self.native
        parsed = [(p, _types.parse(text)) for p, text in params]
        names = tuple(p for p, _ in parsed)
        argtypes, converters, framed = [], [], False
        for _, ty in parsed:
            ctype, convert, takes_frame = self._parameter(ty)
            argtypes += ctype
            converters.append((convert, takes_frame))
            framed |= takes_frame
        restype, wrap = self._result(_types.parse(result))
        native_function = native.export(symbol)
        poisoned = native.poisoned
        native_function.argtypes = argtypes
        native_function.restype = restype

        bind = binder(name, names)

        def convert_all(values, frame):
            raw = []
            for parameter, value, (convert, takes_frame) in zip(names, values, converters):
                try:
                    if takes_frame:
                        item = convert(value, frame)
                    else:
                        item = convert(value)
                except _REFUSALS as error:
                    raise _named(f"{name}(), argument {parameter!r}", error) from None
                if type(item) is tuple:
                    raw += item
                else:
                    raw.append(item)
            return raw

        def plain(*args, **kwargs):
            raw = convert_all(bind(args, kwargs), None)
            native.ready()
            value = native_function(*raw)
            if poisoned[0]:
                native.ask()
            return wrap(value) if wrap else value

        def borrowing(*args, **kwargs):
            values = bind(args, kwargs)
            frame = _Frame()
            held = []
            try:
                raw = convert_all(values, frame)
                native.ready()
                # In one order for every call, so that two calls can't wait for each other.
                for owned in sorted({id(o): o for o, _ in frame.owned}.values(), key=id):
                    owned.lock.acquire()
                    if owned.busy:
                        owned.lock.release()
                        raise RuntimeError(f"{name}(): this thread already uses the handle")
                    owned.busy = True
                    held.append(owned)
                    if not owned.address:
                        raise ValueError(f"{name}(): a handle is closed")
                raw = [item.address if type(item) is _Owned else item for item in raw]
                value = native_function(*raw)
                if poisoned[0]:
                    native.ask(frame)
            finally:
                for owned in held:
                    owned.busy = False
                    owned.lock.release()
                frame.release()
            return wrap(value) if wrap else value

        return self._finish(borrowing if framed else plain, name, names, doc)

    def freeing(self, name, handle, parameter, doc=""):
        """The export that frees a handle, as a function of the handle."""

        def free(value):
            if type(value) is not handle:
                raise TypeError(
                    f"{name}(), argument {parameter!r}: expected a {handle.__name__} handle, "
                    f"not {_kind(value)}"
                )
            if value.closed:
                raise ValueError(f"{name}(): the handle is closed")
            if value._owned.native.poisoned[0]:
                value._owned.native.refuse()
            value.close()

        return self._finish(free, name, (parameter,), doc)

    def _finish(self, function, name, names, doc):
        kind = inspect.Parameter.POSITIONAL_OR_KEYWORD
        function.__name__ = function.__qualname__ = name
        function.__module__ = self.module
        function.__doc__ = doc
        function.__signature__ = inspect.Signature([inspect.Parameter(n, kind) for n in names])
        return function
