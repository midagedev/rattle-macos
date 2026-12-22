# SPDX-License-Identifier: Apache-2.0
"""Run a module's calls in a worker process, for a caller that asks for it.

Nothing imports this file until a module is loaded with isolated() or RATTLE_NATIVE_ISOLATED. The
generated module is the same. Its Library is then the one below, which checks the arguments as usual
and sends copies to the worker. The worker is a new interpreter that loads the module the usual way.

Messages are bytes from `marshal`, which can't run code. A message is a request or its one answer.
Small arguments are in the message. Large ones go through a block of shared memory that only this
process and one worker have, so a stray write in one worker can't reach another one's data.
"""

import collections
import contextlib
import ctypes
import importlib.util
import keyword
import marshal
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import types
import warnings
import weakref
import zlib
from dataclasses import dataclass
from multiprocessing import resource_tracker
from multiprocessing.connection import Connection, wait
from multiprocessing.shared_memory import SharedMemory
from typing import Callable, Iterable, Optional, Union

from . import _runtime, _types
from ._runtime import RattleCrashed

VARIABLE = "RATTLE_NATIVE_ISOLATED"
LARGE = 1 << 16  # bytes of arguments from which a call uses shared memory
ALIGNMENT = 64
MARSHAL = 2  # without references, so equal values have equal bytes
ERRORS = {e.__name__: e for e in (TypeError, ValueError, OverflowError, BufferError, RuntimeError)}
START = (
    "import sys; sys.path[:] = sys.argv[2:]; from rattle_native import _isolation as i; "
    "i.serve(int(sys.argv[1]))"
)


class ResultMismatch(_runtime.RattleError):
    """A checksum was wrong, or copies of a call didn't agree. The call gives no result.

    `reason` is "input" (what the worker got), "result" (what it answered, or no agreement), "caller"
    (an argument in this process changed during the call) or "limit" (more than max_corrections).
    """

    def __init__(self, text, reason):
        super().__init__(text)
        self.reason = reason


class MismatchWarning(RuntimeWarning):
    """One of three copies was wrong, and the call gave the answer of the other two."""


@dataclass(frozen=True)
class Mismatch:
    """What on_mismatch gets. It has nothing of the arguments or the results."""

    function: str
    time: float  # as time.time()
    copy: Optional[int]  # 1, 2 or 3, or None if nobody can tell which was wrong
    reason: str  # "input", "result", "caller", "crash" or "timeout"
    count: int  # of this module, with this one


@dataclass(frozen=True)
class Isolation:
    """How isolated() runs the calls.

    timeout          the seconds that a call may take. Then its worker is killed.
    checksums        a CRC-32 of the arguments and results, checked on both sides of each copy
    copies           1, 2 or 3. With 2, two workers run the call, and the call raises ResultMismatch
                     if the answers differ. With 3, a third worker then decides, and checksums are on.
    repeatable       the functions that copies is for, or True for all of them. They must give the same
                     answer each time and have no other effect. Nothing checks that. Others run once.
    on_mismatch      called with a Mismatch each time, before the call returns or raises. If it raises,
                     the caller gets that.
    max_corrections  after this many mismatches, raise instead of correcting. 0 never corrects.
    """

    timeout: Optional[float] = None
    checksums: bool = False
    copies: int = 1
    repeatable: Union[bool, Iterable[str]] = ()
    on_mismatch: Optional[Callable[[Mismatch], object]] = None
    max_corrections: Optional[int] = None

    def __post_init__(self):
        if self.timeout is not None and not self.timeout > 0:
            raise ValueError("timeout is a number of seconds above 0, or None")
        if self.copies not in (1, 2, 3):
            raise ValueError("copies is 1, 2 or 3")
        if isinstance(self.repeatable, str):
            raise TypeError("repeatable is a list of names, or True")
        if self.copies > 1 and not self.repeatable:
            raise ValueError("copies above 1 needs repeatable: the functions that may run twice")
        if self.copies < 3 and self.max_corrections is not None:
            raise ValueError("max_corrections is for copies=3: nothing else corrects")
        if not isinstance(self.repeatable, bool):
            object.__setattr__(self, "repeatable", frozenset(self.repeatable))
        object.__setattr__(self, "checksums", bool(self.checksums or self.copies == 3))


def _memory(address, size):
    return (ctypes.c_char * size).from_address(address)


def _address_of(data):
    """Where a bytes object has its bytes, for as long as it lives."""
    return ctypes.cast(ctypes.c_char_p(data), ctypes.c_void_p).value


def _seal(message, checksums):
    """The bytes to send, with their checksum in front if there are any."""
    data = marshal.dumps(message, MARSHAL)
    return zlib.crc32(data).to_bytes(4, "little") + data if checksums else data


def _unseal(data, checksums):
    """What _seal() got, as bytes, or None if the checksum is wrong."""
    if not checksums:
        return data
    data = memoryview(data)
    return (
        data[4:].tobytes() if zlib.crc32(data[4:]) == int.from_bytes(data[:4], "little") else None
    )


# ------------------------------------------------------------------------------ the caller's process


_memcmp = ctypes.CDLL(None).memcmp
_memcmp.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t)


class _Block:
    """Shared memory for one worker. It has a name only until the worker has opened it."""

    def __init__(self, size):
        self.shared = SharedMemory(create=True, size=size)
        self.size = size
        self.named = True
        self.address = ctypes.addressof(ctypes.c_char.from_buffer(self.shared.buf))

    def forget_name(self):
        if self.named:
            self.named = False
            with contextlib.suppress(FileNotFoundError):
                self.shared.unlink()

    def close(self, owned):
        if owned:
            self.forget_name()
        with contextlib.suppress(BufferError):
            self.shared.close()


class _Job:
    """One request. `memory` has (address, size, mutable) for all that the call borrows here."""

    def __init__(self, items, memory=(), checksums=False, repeated=False):
        self.items = items
        self.memory = memory
        self.repeated = repeated
        self.sums = [zlib.crc32(_memory(a, s)) for a, s, _ in memory] if checksums else []
        self.places, self.total = [], 0
        for _, size, _ in memory:
            self.places.append(self.total)
            self.total += (size + ALIGNMENT - 1) // ALIGNMENT * ALIGNMENT

    def is_unchanged(self):
        """Whether the caller's memory still has what the checksums were made of."""
        return not self.sums or [zlib.crc32(_memory(a, s)) for a, s, _ in self.memory] == self.sums

    def changed(self):
        return [(i, a, s) for i, (a, s, mutable) in enumerate(self.memory) if mutable]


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
        self.block = None
        about = (
            library.module_file,
            library.module,
            library.signatures,
            library.settings.checksums,
        )
        self.send(marshal.dumps(about, MARSHAL))

    def give(self, job, fault=()):
        """The request for this worker, whose arguments have been copied for it alone."""
        if job.total < LARGE:
            where, inputs = None, [ctypes.string_at(a, s) for a, s, _ in job.memory]
        else:
            if self.block is None or self.block.size < job.total:
                if self.block:
                    self.block.close(True)
                self.block = _Block((job.total + (1 << 20) - 1) >> 20 << 20)
            where = self.block.shared.name
            inputs = [(place, size) for place, (_, size, _) in zip(job.places, job.memory)]
            for place, (address, size, _) in zip(job.places, job.memory):
                ctypes.memmove(self.block.address + place, address, size)
        return (*job.items(), where, inputs, job.sums, job.repeated, *fault)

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
        owned = self.owner == os.getpid()
        if self.block:
            self.block.close(owned)
        if not owned:  # a fork: it belongs to the parent
            return None
        # It may have ended by itself already, and then the code is its own.
        with contextlib.suppress(subprocess.TimeoutExpired):
            return self.process.wait(0.5 if self.process.poll() is None else 0)
        self.process.kill()
        return self.process.wait()

    def kill(self):
        if self.owner == os.getpid():
            self.process.kill()
        return self.stop()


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
    """The workers of one module, and the calls to them, one at a time.

    The first worker has the handles and whatever else the library remembers. The others run only the
    copies of repeatable calls, each in its own process.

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
        self.workers = [None] * (1 if settings.copies == 1 else 1 + settings.copies)
        self.mismatches = 0
        # Only for the tests: what goes wrong in which worker. It is "input", "result", "buffer", "late buffer",
        # "message", "crash" or "hang".
        self.faults = {}
        self.closed = False
        # A handle's address is its worker's generation and its number there.
        self.generation = 1
        self.lost = {}
        self.unfreed = collections.deque()
        self.finalizer = weakref.finalize(self, _stop, self.workers)
        _pools.add(self)

    def after_fork(self):
        self.calls, self.lock = threading.Lock(), threading.Lock()
        _stop(self.workers)
        self.drop("the process was forked")

    def drop(self, why):
        """Give up the first worker, and with it every handle."""
        self.stop(0)
        self.lost[self.generation] = why
        self.generation += 1
        self.unfreed.clear()
        with self.lock:
            self.live.clear()

    def close(self):
        with self.calls:
            self.closed = True
            _stop(self.workers)
            self.drop("its `with` block has ended")

    def stop(self, *indexes):
        """End these workers now, whatever they are doing. The next call to one starts it again."""
        for index in indexes:
            worker, self.workers[index] = self.workers[index], None
            if worker:
                worker.kill()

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
                self.run("freeing a handle", _Job(lambda n=address & 0xFFFFFFFF: ("free", n)))

    def call(self, name, job):
        """Run a call in the first worker. This gives the value and the worker's generation."""
        try:
            with self.calls:
                self.check_open(name)
                self.flush()
                value = self.run(name + "()", job)
                self.store(name, job, self.outputs(job, 0))
                return value, self.generation
        except ResultMismatch as error:
            self.tell(name, None, error.reason, error)

    def check_open(self, name):
        if self.closed:
            raise _runtime.RattleError(f"{name}(): the isolated module is closed")

    def run(self, label, job):
        try:
            (answer,) = self.ask(label, job, 0)
            if isinstance(answer, Exception):
                raise answer
        except BaseException as error:
            self.drop(str(error) or type(error).__name__)
            raise
        if marshal.loads(answer)[0] == "panic":
            # The library in the worker can't be used again. A new worker has a new one.
            self.drop("a panic")
        return _open(answer)

    def ask(self, label, job, *indexes):
        """Send a job to some workers at once. This gives an answer or an exception for each.

        A worker that didn't answer well is ended. Nothing is sent twice to one worker.
        """
        checksums = self.settings.checksums
        answers = {}
        try:
            for index in indexes:
                if self.workers[index] is None:
                    self.start(index)
            for index in indexes:
                fault = (self.faults[index],) if index in self.faults else ()
                worker = self.workers[index]
                worker.send(_seal(worker.give(job, fault), checksums))
            waiting = {self.workers[index].connection: index for index in indexes}
            end = self.settings.timeout and time.monotonic() + self.settings.timeout
            while waiting:
                ready = wait(waiting, end and max(0, end - time.monotonic()))
                for connection in ready or list(waiting):
                    index = waiting.pop(connection)
                    answers[index] = (
                        self.receive(label, job, index) if ready else self.late(label, index)
                    )
        except BaseException:
            # Even after a KeyboardInterrupt a worker is busy, and its answer would be the next one's.
            self.stop(*indexes)
            raise
        return [answers[index] for index in indexes]

    def start(self, index):
        worker = self.workers[index] = _Worker(self.library)
        if worker.receive() is None:
            code = worker.stop()
            self.workers[index] = None
            raise _runtime.RattleError(f"the worker process didn't start: exit code {code}")

    def late(self, label, index):
        self.stop(index)
        return _late(label, self.settings.timeout)

    def receive(self, label, job, index):
        """A worker's answer as bytes, or the exception for it."""
        answer = self.workers[index].receive()
        if answer is None:
            code = self.workers[index].stop()
            self.workers[index] = None
            return _crashed(label, code)
        if self.workers[index].block:
            self.workers[index].block.forget_name()
        data = _unseal(answer, self.settings.checksums)
        if data is not None:
            kind, *rest = marshal.loads(data)
            self.workers[index].answer = rest
            if kind == "done" and job.sums:
                found = [zlib.crc32(_memory(a, s)) for a, s in self.outputs(job, index)]
                if found != rest[2]:
                    data = None
            if data and kind != "input":
                return data
        self.stop(index)
        if data is None:
            return ResultMismatch(f"{label}: the checksum of the answer is wrong", "result")
        if not job.is_unchanged():
            return _changed(label, "during the call")
        return ResultMismatch(f"{label}: the checksum of what the worker got is wrong", "input")

    def outputs(self, job, index):
        """Where the changed memory is, as (address, size), until this worker's next call."""
        worker = self.workers[index]
        if job.total >= LARGE:
            return [(worker.block.address + job.places[i], size) for i, _, size in job.changed()]
        # The bytes objects are in worker.answer for as long.
        return [(_address_of(data), len(data)) for data in worker.answer[1]]

    def agree(self, job, answers, one, two):
        """Whether two workers gave the same answer, bit for bit. They are counted from 1."""
        if answers[one - 1] != answers[two - 1] or not isinstance(answers[one - 1], bytes):
            return False
        if job.total < LARGE or marshal.loads(answers[one - 1])[0] != "done":
            return True
        pairs = zip(self.outputs(job, one), self.outputs(job, two))
        return not any(_memcmp(a, b, size) for (a, size), (b, _) in pairs)

    def store(self, name, job, outputs):
        """Write the changed memory back to the caller's."""
        if not job.is_unchanged():
            raise _changed(name + "()", "during the call")
        for (_, address, size), (source, _) in zip(job.changed(), outputs):
            sums = job.sums and zlib.crc32(_memory(source, size))
            ctypes.memmove(address, source, size)
            if job.sums and zlib.crc32(_memory(address, size)) != sums:
                raise _changed(name + "()", "while the result was copied")

    def tell(self, function, copy, reason, error=None):
        """Count a mismatch and tell the caller: through the callback, and an exception or a warning."""
        limit = self.settings.max_corrections
        with self.lock:
            self.mismatches += 1
            count = self.mismatches
        if self.settings.on_mismatch:
            self.settings.on_mismatch(Mismatch(function, time.time(), copy, reason, count))
        if error:
            raise error
        if limit is not None and count > limit:
            raise ResultMismatch(
                f"{function}(): {count} mismatches, and the limit is {limit}. Repeated ones suggest "
                "bad memory, or a function that doesn't always give the same answer",
                "limit",
            )
        # The caller of the module's function: this, repeat() or call(), the function.
        warnings.warn(
            f"{function}(): copy {copy} was wrong ({reason}), and the other two agree",
            MismatchWarning,
            stacklevel=4,
        )

    def repeat(self, name, job):
        """Run a call in two workers, and in a third if they disagree. This gives what two agree on."""
        label, wrong, error = name + "()", None, None
        with self.calls:
            self.check_open(name)
            answers = self.ask(label, job, 1, 2)
            finished = [i for i in (1, 2) if isinstance(answers[i - 1], bytes)]
            good = 1
            if self.agree(job, answers, 1, 2):
                pass
            elif finished and self.settings.copies == 3:
                # The arguments are copied again from the caller's, and the worker checks them.
                answers += self.ask(label, job, 3)
                good = next((i for i in finished if self.agree(job, answers, i, 3)), None)
                if good:
                    wrong = 3 - good
                else:
                    error = ResultMismatch(f"{label}: no two of three copies agree", "result")
            else:
                failed = [a for a in answers if not isinstance(a, bytes)]
                text = f"{label}: the two copies gave different answers"
                error = failed[0] if failed else ResultMismatch(text, "result")
            answer = good and answers[good - 1]
            done = not error and marshal.loads(answer)[0] == "done"
            outputs = self.outputs(job, good) if done else []
            if wrong:
                # The caller hears of it before its memory changes, and that is without the lock.
                kept = [ctypes.string_at(a, s) for a, s in outputs]
                self.stop(wrong, 3)
            elif done:
                try:
                    self.store(name, job, outputs)
                except ResultMismatch as changed:
                    error = changed
            if error or not done:
                self.stop(*range(1, len(self.workers)))
        if wrong:
            self.tell(name, wrong, _reason(answers[wrong - 1]))
        elif isinstance(error, ResultMismatch):
            self.tell(name, None, error.reason, error)
        elif error:
            raise error
        value = _open(answer)
        if wrong:
            try:
                self.store(name, job, [(_address_of(data), len(data)) for data in kept])
            except ResultMismatch as changed:
                self.tell(name, None, changed.reason, changed)
        return value, None


def _reason(answer):
    if isinstance(answer, RattleCrashed):
        return "timeout" if answer.timed_out else "crash"
    return getattr(answer, "reason", "result")


def _open(answer):
    """The value in an answer, or the error that it tells."""
    kind, *rest = marshal.loads(answer)
    if kind == "done":
        return rest[0]
    if kind == "panic":
        raise _runtime.RattlePanic(rest[0])
    raise ERRORS.get(kind, _runtime.RattleError)(rest[0])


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


def _changed(name, when):
    text = f"{name}: an argument in this process changed {when}. Another thread may have written it"
    return ResultMismatch(text, "caller")


def _has_pointer(struct):
    return any(
        t is ctypes.c_void_p or (isinstance(t, type(ctypes.Structure)) and _has_pointer(t))
        for _, t in struct._fields_
    )


class IsolatedLibrary(_runtime.Library):
    """What a generated module gets as its Library in this mode."""

    def _connect(self, path):
        self.signatures = {}
        self.settings = _wanted.settings if wants(self.module) else Isolation()
        return _Pool(self, self.settings)

    def handle(self, name, free=None, doc=""):
        namespace = {"__doc__": doc or None, "__module__": self.module, "__slots__": ()}
        namespace["_free"] = staticmethod(self.native.free) if free else None
        self.types[name] = type(name, (RemoteHandle,), namespace)
        return self.types[name]

    def _is_handle(self, ty):
        cls = self.types.get(ty.name)
        return cls is not None and issubclass(cls, _runtime.Handle)

    def _cannot_cross(self, ty):
        """Why a value of this type can't go to another process, or None."""
        cls = self.types.get(ty.name)
        if ty.kind == "ptr" and not self._is_handle(ty):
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
        everything = [t for _, t in parsed] + [out]
        refusal = next(filter(None, map(self._cannot_cross, everything)), None)
        settings = pool.settings
        named = settings.repeatable is True or name in settings.repeatable
        repeated = settings.copies > 1 and named
        if repeated and not refusal and any(map(self._is_handle, everything)):
            refusal = "each copy would have a handle of its own"
        if refusal and settings.repeatable is not True and named:
            raise ValueError(f"{name}() can't be repeatable: {refusal}")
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

                def items():
                    # A handle's number holds only for the worker that is there when the call begins.
                    owned = _runtime._Owned
                    return (
                        "call",
                        name,
                        [pool.number(i.address) if type(i) is owned else i for i in wire],
                    )

                run = pool.repeat if repeated else pool.call
                value, generation = run(name, _Job(items, memory, settings.checksums, repeated))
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
        self.masks = {}
        self.block = None
        self.calls = {
            name: ([_types.parse(p) for p in params], _types.parse(result))
            for name, (params, result) in signatures.items()
        }

    def answer(self, request):
        if request[0] == "free":
            self.handles.pop(request[1]).close()
            return ("done", None, [], [])
        _, name, items, where, inputs, sums, repeated, *fault = request
        fault = fault[0] if fault else None
        params, result = self.calls[name]
        if where:
            self.attach(where)
            memory = [self.block.buf[place : place + size] for place, size in inputs]
        else:
            memory = [bytearray(data) for data in inputs]
        if fault == "input":
            memory[0][0] ^= 4
        if [zlib.crc32(m) for m in memory if sums] != sums:
            return ("input",)
        left = iter(memory)
        arguments = [self.argument(ty, item, left) for ty, item in zip(params, items)]
        # A name that is a Python keyword has an underscore at the end in the module.
        function = getattr(self.module, name + "_" if keyword.iskeyword(name) else name)
        value = self.result(result, function(*arguments))
        borrowed = [ty for ty, item in zip(params, items) if self.has_memory(ty, item)]
        changed = [(ty, m) for ty, m in zip(borrowed, memory) if ty.mutable]
        if repeated:
            value = self.without_padding(result, value)
            for ty, data in changed:
                data[:] = self.without_padding(ty, data)
        if fault == "result":
            value += 1
        if fault == "buffer":
            changed[0][1][-1] ^= 4
        if fault in ("crash", "hang"):
            time.sleep(60 if fault == "hang" else 0)
            os._exit(9)
        result_sums = [zlib.crc32(m) for _, m in changed if sums]
        if fault == "late buffer":
            changed[0][1][0] ^= 4
        # In shared memory, the caller sees the changes.
        return ("done", value, [] if where else [bytes(m) for _, m in changed], result_sums)

    def attach(self, name):
        if self.block and self.block.name == name:
            return
        if self.block:
            with contextlib.suppress(BufferError):
                self.block.close()
        if sys.version_info >= (3, 13):
            self.block = SharedMemory(name, track=False)
            return
        # Before 3.13 this process would start a tracker, which removes the caller's memory at the end.
        register, resource_tracker.register = resource_tracker.register, lambda *_: None
        try:
            self.block = SharedMemory(name)
        finally:
            resource_tracker.register = register

    def without_padding(self, ty, data):
        """The same, with zeros between the fields of structs. C leaves anything there."""
        cls = self.types.get(ty.name)
        if not data or cls is None:
            return data
        if cls not in self.masks:
            self.masks[cls] = bytes(_mask(cls))
        mask = self.masks[cls]
        if 0 not in mask:
            return data
        mask *= len(data) // len(mask)
        both = int.from_bytes(data, "little") & int.from_bytes(mask, "little")
        return both.to_bytes(len(data), "little")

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
                return bytes(data).decode("utf-32-le")
            if item or ty.name in self.types:
                return (cls * item).from_buffer(data) if item else (cls * 0)()
            return memoryview((cls * 1)())[:0]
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


def _mask(struct):
    """255 for each byte that a field has, and 0 for padding."""
    mask = bytearray(ctypes.sizeof(struct))
    for name, kind in struct._fields_:
        start, size = getattr(struct, name).offset, ctypes.sizeof(kind)
        inner = isinstance(kind, type(ctypes.Structure))
        mask[start : start + size] = _mask(kind) if inner else b"\xff" * size
    return mask


def serve(descriptor):
    """The worker's whole life. It ends when the caller closes the connection or ends."""
    # Ctrl-C is for the caller, which then ends this process.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    connection = Connection(descriptor)
    try:
        setup = connection.recv_bytes()
    except (EOFError, OSError):  # the caller is gone
        return
    path, name, signatures, checksums = marshal.loads(setup)
    spec = _file_spec(path, name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    server = _Server(module, signatures)
    try:
        connection.send_bytes(b"ready")
    except OSError:  # the caller is gone
        return
    while True:
        try:
            request = connection.recv_bytes()
        except (EOFError, OSError):
            os._exit(0)
        request = _unseal(request, checksums)
        request = marshal.loads(request) if request else ()
        try:
            answer = server.answer(request) if request else ("input",)
        except _runtime.RattlePanic as error:
            answer = ("panic", str(error))
        except Exception as error:
            answer = (type(error).__name__, str(error))
        answer = _seal(answer, checksums)
        if request and request[-1] == "message":
            answer = answer[:-1] + bytes([answer[-1] ^ 4])
        connection.send_bytes(answer)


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


def mismatch_count(module):
    """How many mismatches the calls of an isolated module have had."""
    return module._library.native.mismatches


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
    if settings.copies > 1 and settings.repeatable is not True:
        unknown = settings.repeatable - set(new._library.signatures)
        if unknown:
            raise ValueError(f"{new.__name__} has no function {sorted(unknown)[0]!r} to repeat")
    new.__class__ = IsolatedModule
    return new
