# SPDX-License-Identifier: Apache-2.0
"""Run a module's calls in a worker process, for a caller that asks for it.

Nothing imports this file until a module is loaded with isolated() or RATTLE_NATIVE_ISOLATED. The
generated module is the same. Its Library is then the one below, which checks the arguments as usual
and sends copies to the worker. The worker is a new interpreter that loads the module the usual way.

Messages are bytes from `marshal`, which can't run code. A message is a request or its one answer.
"""

import collections
import contextlib
import ctypes
import importlib.util
import marshal
import os
import signal
import socket
import subprocess
import sys
import threading
import types
import weakref
from dataclasses import dataclass
from multiprocessing.connection import Connection, wait
from typing import Optional

from . import _runtime, _types
from ._runtime import RattleCrashed

VARIABLE = "RATTLE_NATIVE_ISOLATED"
MARSHAL = 2  # without references, so equal values have equal bytes
ERRORS = {e.__name__: e for e in (TypeError, ValueError, OverflowError, BufferError, RuntimeError)}
START = (
    "import sys; sys.path[:] = sys.argv[2:]; from rattle_native import _isolation as i; "
    "i.serve(int(sys.argv[1]))"
)


@dataclass(frozen=True)
class Isolation:
    """How isolated() runs the calls.

    timeout: the seconds that a call may take. Then its worker is killed.
    """

    timeout: Optional[float] = None

    def __post_init__(self):
        if self.timeout is not None and not self.timeout > 0:
            raise ValueError("timeout is a number of seconds above 0, or None")


# ------------------------------------------------------------------------------ the caller's process


class _Worker:
    """One worker process. Only its _Pool uses it."""

    def __init__(self, library):
        ours, theirs = socket.socketpair()
        path = sys.path + [os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
        path = [os.path.abspath(p) for p in path if isinstance(p, str)]
        env = {k: v for k, v in os.environ.items() if k != VARIABLE}
        with theirs:
            command = [sys.executable, "-I", "-S", "-c", START, str(theirs.fileno()), *path]
            self.process = subprocess.Popen(command, pass_fds=(theirs.fileno(),), env=env)
        self.connection = Connection(ours.detach())
        self.owner = os.getpid()
        self.send(marshal.dumps((library.module_file, library.module, library.signatures), MARSHAL))

    def send(self, message):
        with contextlib.suppress(OSError):  # it has ended, which the answer's absence tells
            self.connection.send_bytes(message)

    def receive(self):
        """The answer, or None if the worker has ended."""
        try:
            return self.connection.recv_bytes()
        except (EOFError, OSError):
            return None

    def stop(self):
        """End the process. This gives its return code."""
        self.connection.close()
        if self.owner != os.getpid():  # a fork: it belongs to the parent
            return None
        # It may have ended by itself already, and then the code is its own.
        with contextlib.suppress(subprocess.TimeoutExpired):
            return self.process.wait(0.5 if self.process.poll() is None else 0)
        self.process.kill()
        return self.process.wait()

    def kill(self):
        if self.owner == os.getpid():
            self.process.kill()
        self.stop()


def _crashed(name, code):
    if code is not None and code < 0:
        with contextlib.suppress(ValueError):
            error = RattleCrashed(f"{name}: the worker ended with {signal.Signals(-code).name}")
            error.signal = -code
            return error
    error = RattleCrashed(f"{name}: the worker ended with exit code {code}")
    error.exitcode = code
    return error


def _late(name, seconds):
    error = RattleCrashed(f"{name}: no answer after {seconds:g} s, so the worker was killed")
    error.timed_out = True
    return error


class _Pool:
    """The worker of one module, and the calls to it, one at a time.

    It is also what handles see as their library: `state`, `poisoned`, `lock` and `live`.
    """

    state = _runtime.READY
    poisoned = b"\0"

    def __init__(self, library, settings):
        self.library = library
        self.settings = settings
        self.calls = threading.Lock()
        self.lock = threading.Lock()
        self.live = set()
        self.workers = [None]
        self.closed = False
        # A handle's address is its worker's generation and its number there.
        self.generation = 1
        self.lost = {}
        self.unfreed = collections.deque()
        self.finalizer = weakref.finalize(self, _stop, self.workers)
        _pools.add(self)

    def after_fork(self):
        self.calls, self.lock = threading.Lock(), threading.Lock()
        self.drop("the process was forked")

    def drop(self, why):
        """Give up the worker, and with it every handle."""
        _stop(self.workers)
        self.lost[self.generation] = why
        self.generation += 1
        self.unfreed.clear()
        with self.lock:
            self.live.clear()

    def close(self):
        with self.calls:
            self.closed = True
            self.drop("its `with` block has ended")

    def number(self, address):
        """A handle's number in the worker."""
        if not address:
            raise ValueError("a handle is closed")
        generation = address >> 32
        if generation != self.generation:
            why = self.lost[generation]
            error = (_runtime.RattlePanic if why == "a panic" else RattleCrashed)(
                f"the handle was lost with its worker: {why}"
            )
            error.refused = True
            raise error
        return address & 0xFFFFFFFF

    def free(self, address):
        """Free a handle now, or before the next call if one is running.

        A finalizer calls this too, maybe on a thread that is inside call().
        """
        if address >> 32 != self.generation:
            return
        self.unfreed.append(address)
        if self.calls.acquire(blocking=False):
            try:
                self.flush()
            finally:
                self.calls.release()

    def flush(self):
        while self.unfreed:
            address = self.unfreed.popleft()
            if address >> 32 == self.generation:
                self.run("freeing a handle", ("free", address & 0xFFFFFFFF))

    def call(self, name, make):
        with self.calls:
            if self.closed:
                raise _runtime.RattleError(f"{name}(): the isolated module is closed")
            self.flush()
            return [*self.run(name + "()", make()), self.generation]

    def run(self, name, request):
        """Send one request and wait for its answer. Nothing is sent twice."""
        request = marshal.dumps(request, MARSHAL)
        try:
            if self.workers[0] is None:
                self.start()
            worker = self.workers[0]
            worker.send(request)
            answer = self.receive(worker, name)
        except BaseException as error:
            # Even after a KeyboardInterrupt the worker is busy, and its answer would be the next one's.
            if self.workers[0]:
                self.workers[0].process.kill()
            self.drop(str(error) or type(error).__name__)
            raise
        kind, *rest = answer
        if kind == "done":
            return rest
        if kind == "panic":
            # The library in the worker can't be used again. A new worker has a new one.
            self.drop("a panic")
            raise _runtime.RattlePanic(rest[0])
        raise ERRORS.get(kind, _runtime.RattleError)(rest[0])

    def start(self):
        worker = self.workers[0] = _Worker(self.library)
        if worker.receive() is None:
            code = worker.stop()
            self.workers[0] = None
            raise _runtime.RattleError(f"the worker process didn't start: exit code {code}")

    def receive(self, worker, name):
        timeout = self.settings.timeout
        if not wait([worker.connection], timeout):
            raise _late(name, timeout)
        answer = worker.receive()
        if answer is None:
            code = worker.stop()
            self.workers[0] = None
            raise _crashed(name, code)
        return marshal.loads(answer)


_pools = weakref.WeakSet()


def _stop(workers):
    for index, worker in enumerate(workers):
        if worker:
            worker.stop()
            workers[index] = None


def _after_fork():
    for pool in list(_pools):
        pool.after_fork()


os.register_at_fork(after_in_child=_after_fork)


class RemoteHandle(_runtime.Handle):
    """A handle whose value is in the worker process."""

    __slots__ = ()

    @property
    def address(self):
        if self.closed:
            raise ValueError(f"the {type(self).__name__} is closed")
        raise NotImplementedError("the value is in a worker process, so it has no address here")

    def release(self):
        self.address

    def __enter__(self):
        if self.closed:
            raise ValueError(f"the {type(self).__name__} is closed")
        return self


def _has_pointer(struct):
    return any(
        t is ctypes.c_void_p or (isinstance(t, type(ctypes.Structure)) and _has_pointer(t))
        for _, t in struct._fields_
    )


class IsolatedLibrary(_runtime.Library):
    """What a generated module gets as its Library in this mode."""

    def _connect(self, path):
        self.signatures = {}
        return _Pool(self, _wanted.settings if wants(self.module) else Isolation())

    def handle(self, name, free=None, doc=""):
        namespace = {"__doc__": doc or None, "__module__": self.module, "__slots__": ()}
        namespace["_free"] = staticmethod(self.native.free) if free else None
        self.types[name] = type(name, (RemoteHandle,), namespace)
        return self.types[name]

    def _cannot_cross(self, ty):
        """Why a value of this type can't go to another process, or None."""
        cls = self.types.get(ty.name)
        if ty.kind == "ptr" and not (cls and issubclass(cls, _runtime.Handle)):
            return "a raw pointer means nothing in another process"
        if cls and issubclass(cls, _runtime.Struct) and _has_pointer(cls):
            return f"{ty.name} has a raw pointer, which means nothing in another process"
        return None

    def function(self, name, symbol, params, result, doc=""):
        pool = self.native
        self.signatures[name] = (tuple(text for _, text in params), result)
        parsed = [(p, _types.parse(text)) for p, text in params]
        out = _types.parse(result)
        names = tuple(p for p, _ in parsed)
        bind = _runtime.binder(name, names)
        refusal = next(filter(None, map(self._cannot_cross, [t for _, t in parsed] + [out])), None)
        senders = [] if refusal else [self._sender(ty) for _, ty in parsed]
        read = None if refusal else self._reader(out)

        def call(*args, **kwargs):
            values = bind(args, kwargs)
            if refusal:
                raise NotImplementedError(f"{name}() can't run isolated: {refusal}")
            frame = _runtime._Frame()
            memory = []
            try:
                wire = []
                for parameter, value, send in zip(names, values, senders):
                    try:
                        wire.append(send(value, frame, memory))
                    except _runtime._REFUSALS as error:
                        raise _runtime._named(f"{name}(), argument {parameter!r}", error) from None

                def request():
                    # A handle's number holds only for the worker that is there when the call begins.
                    items = [
                        pool.number(i.address) if type(i) is _runtime._Owned else i for i in wire
                    ]
                    inputs = [ctypes.string_at(address, size) for address, size, _ in memory]
                    return ("call", name, items, inputs)

                value, outputs, generation = pool.call(name, request)
                changed = [(a, s) for a, s, mutable in memory if mutable]
                for (address, size), data in zip(changed, outputs):
                    ctypes.memmove(address, data, size)
            finally:
                frame.release()
            return read(value, generation) if read else value

        return self._finish(call, name, names, doc)

    def _sender(self, ty):
        """A function that checks an argument and says what to send. It adds to the memory to copy."""
        ctypes_, convert, takes_frame = self._parameter(ty)
        cls = self.types.get(ty.name)
        opaque = cls is not None and issubclass(cls, _runtime.Handle)
        if ty.kind == "scalar":
            return lambda value, frame, memory: convert(value)
        if ty.kind == "named":
            return lambda value, frame, memory: bytes(convert(value))
        if ty.kind == "ptr" and not takes_frame:

            def null(value, frame, memory):
                if value is not None:
                    raise TypeError("a raw pointer means nothing in the worker process: pass None")

            return null
        if opaque:

            def borrow(value, frame, memory):
                if ty.kind == "ptr" and not isinstance(value, _runtime.Handle):
                    if value is not None:
                        raise TypeError("a raw pointer means nothing in the worker process")
                    return None
                owned = convert(value, frame)
                if owned is not None and not owned.address:
                    raise ValueError("a handle is closed")
                return owned

            return borrow
        size = ctypes.sizeof(cls or _runtime._CTYPES[ty.name])

        def copy(value, frame, memory):
            place = convert(value, frame)
            if place is None:
                return None
            address, count = place if ty.kind == "slice" else (place, 1)
            memory.append((address, count * size, ty.mutable))
            return count

        return copy

    def _reader(self, ty):
        cls = self.types.get(ty.name)
        if ty.kind == "scalar" and ty.name == "char":
            return lambda code, _: chr(code)
        if ty.kind == "named":
            return lambda data, _: cls.from_buffer_copy(data)
        if ty.kind == "ptr":
            pool = self.native
            return lambda number, worker: number and cls._adopt(pool, worker << 32 | number)
        return None


# ----------------------------------------------------------------------------------- the worker's side


class _Server:
    def __init__(self, module, signatures):
        self.module = module
        self.types = module._library.types
        self.handles = {}
        self.count = 0
        self.calls = {
            name: ([_types.parse(p) for p in params], _types.parse(result))
            for name, (params, result) in signatures.items()
        }

    def answer(self, request):
        if request[0] == "free":
            self.handles.pop(request[1]).close()
            return ("done", None, [])
        _, name, items, inputs = request
        params, result = self.calls[name]
        memory = [bytearray(data) for data in inputs]
        left = iter(memory)
        arguments = [self.argument(ty, item, left) for ty, item in zip(params, items)]
        value = self.result(result, getattr(self.module, name)(*arguments))
        mutable = [ty.mutable for ty, item in zip(params, items) if self.has_memory(ty, item)]
        return ("done", value, [bytes(m) for m, changed in zip(memory, mutable) if changed])

    def is_handle(self, ty):
        cls = self.types.get(ty.name)
        return cls is not None and issubclass(cls, _runtime.Handle)

    def has_memory(self, ty, item):
        borrowed = ty.kind in ("slice", "ref", "option") and not self.is_handle(ty)
        return borrowed and item is not None

    def argument(self, ty, item, memory):
        """The value that the module's function takes."""
        if ty.kind == "scalar":
            return chr(item) if ty.name == "char" else item
        cls = self.types.get(ty.name)
        if ty.kind == "named":
            return cls.from_buffer_copy(item)
        if item is None:
            return None
        if not self.has_memory(ty, item):
            return self.handles[item]
        cls = cls or _runtime._CTYPES[ty.name]
        data = next(memory)
        if ty.kind == "slice":
            if ty.name == "char":
                return data.decode("utf-32-le")
            return (cls * item).from_buffer(data) if item else (cls * 0)()
        box = cls.from_buffer(data)
        if ty.name in self.types or ty.mutable:
            return box
        return chr(box.value) if ty.name == "char" else box.value

    def result(self, ty, value):
        if value is None:
            return None
        if ty.kind == "named":
            return bytes(value)
        if ty.kind == "ptr":
            self.count += 1
            self.handles[self.count] = value
            return self.count
        return ord(value) if ty.name == "char" else value


def serve(descriptor):
    """The worker's whole life. It ends when the caller closes the connection or ends."""
    # Ctrl-C is for the caller, which then ends this process.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    connection = Connection(descriptor)
    path, name, signatures = marshal.loads(connection.recv_bytes())
    spec = _file_spec(path, name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    server = _Server(module, signatures)
    connection.send_bytes(b"ready")
    while True:
        try:
            request = connection.recv_bytes()
        except (EOFError, OSError):
            os._exit(0)
        try:
            answer = server.answer(marshal.loads(request))
        except _runtime.RattlePanic as error:
            answer = ("panic", str(error))
        except Exception as error:
            answer = (type(error).__name__, str(error))
        connection.send_bytes(marshal.dumps(answer, MARSHAL))


# ------------------------------------------------------------------------------------------- loading


class _Wanted(threading.local):
    """Set while isolated() runs the code of one generated module."""

    name = settings = None


_wanted = _Wanted()


def wants(module):
    return _wanted.name == module


def _file_spec(path, name=None):
    name = name or os.path.splitext(os.path.basename(path))[0]
    return importlib.util.spec_from_file_location(name, path)


class IsolatedModule(types.ModuleType):
    """A generated module whose calls run in a worker. The end of a `with` block ends the worker."""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._library.native.close()


def isolated(module, settings=None):
    """Load a module that build() made so that its calls run in a worker process.

    module is a module's full name, the module itself, a Build or the path of its .py file. This is a
    module of its own, beside one that was imported the usual way. Its functions take the same
    arguments and raise the same errors, and RattleCrashed if the worker ends. The worker starts at
    the first call and ends with the `with` block or with this process.
    """
    if settings is None:
        settings = Isolation()
    elif not isinstance(settings, Isolation):
        raise TypeError(f"expected an Isolation, not {type(settings).__name__}")
    path = getattr(module, "module_file", None)
    if isinstance(module, os.PathLike) or (isinstance(module, str) and module.endswith(".py")):
        path = module
    if path is not None:
        spec = _file_spec(os.path.abspath(path))
    else:
        name = module if isinstance(module, str) else module.__name__
        spec = importlib.util.find_spec(name)
        if spec is None:
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)
    new = importlib.util.module_from_spec(spec)
    _wanted.name, _wanted.settings = spec.name, settings
    try:
        spec.loader.exec_module(new)
    finally:
        _wanted.name = _wanted.settings = None
    if not isinstance(getattr(new, "_library", None), IsolatedLibrary):
        raise TypeError(f"{new.__name__} is not a module that rattle-native made")
    new.__class__ = IsolatedModule
    return new
