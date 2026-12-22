# SPDX-License-Identifier: Apache-2.0
"""Read actual MIR Units from proof-driver inputs. No command lines are replayed."""
from dataclasses import dataclass
import mmap
from pathlib import Path
import re
import sys

PORT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PORT / 'M7-mir-step'))
from boundary import Reader, checked
sys.path.pop(0)


@dataclass(frozen=True)
class Unit:
    path: Path
    offset: int
    data: bytes


class Prefix(Reader):
    """Read only through the last Unit, never into the interface tail."""
    def __init__(self, data, version):
        super().__init__(data)
        self.limit = len(data) - 8 - int.from_bytes(data[-8:], 'little')
        magic = b'rattle ' + version + b' proof\n'
        if self.take(len(magic)) != magic or self.number(8) != 10 or checked(self.take(10)) != bytes(2):
            raise ValueError('wrong proof header or compiler version')
        # known-logic/src/lib.rt stamp, then cli/rattle/src/inputs.rt StoredInputs.
        end = data.find(b'\0', self.pos, self.limit)
        if end <= self.pos or data[end-1] != 10:
            raise ValueError('missing logic stamp')
        self.pos = end + 1
        for suffix in [8] * 6 + [0]:
            for _ in range(self.count()):
                self.skip(self.count() + suffix)
        # StoredIds contains Claim = (ItemId, (ItemId, bytes)).
        for _ in range(self.count()):
            self.skip(16)
            self.skip(self.count())

    def skip(self, n):
        if n > self.limit - self.pos:
            raise ValueError('truncated proof header or unit')
        self.pos += n

    def take(self, n):
        start = self.pos
        self.skip(n)
        return self.data[start:self.pos]

    def flag(self):
        tag = self.number(1)
        if tag > 1:
            raise ValueError('noncanonical option or boolean')
        return tag

    def named(self, tail):
        for _ in range(self.count()):
            self.skip(8)
            self.skip(self.count())
            if tail == 'bool':
                self.flag()
            if tail == 'ids':
                self.skip(8 * self.count())

    def lower(self, index):
        # prover/src/theorem.rt Theorem.encode after mir. Upper-layer
        # metadata is not needed to delimit a subsequent MIR Unit.
        self.named('bool')  # left_out
        self.skip(4)        # opaque_count
        for _ in range(self.count()):
            self.skip(self.count())
        self.named('ids')   # headers
        self.skip(8 * self.count())
        self.skip(self.number(4))
        if self.flag():
            self.skip(4)
        self.skip(4)
        # prover/src/instances.rt Scheme, including types/src/level.rt Level.
        for _ in range(self.count()):
            self.skip(8)
            self.skip(self.count())
            self.skip(4)
            for _ in range(self.count()):
                self.skip(self.count())
            if self.flag():
                self.skip(self.count())
            if self.flag():
                self.skip(4)
                self.skip(self.count())
            for _ in range(self.count()):
                self.skip(8)
                for _ in range(self.count()):
                    self.skip(10)
                    self.flag()
        for _ in range(3):  # proved, imported, used
            self.skip(16 * self.count())
        self.named('ids')
        self.flag()
        self.named('name')
        if not self.flag() or self.number(4) != index:
            raise ValueError('wrong proof layer ordinal')
        if self.count():
            raise ValueError('unexpected lower-layer assembly')
        self.named('name')
        if self.count():
            raise ValueError('unexpected lower-layer foreign table')


def units(path, version, crate, inventory):
    with path.open('rb') as handle, mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as data:
        reader = Prefix(data, version)
        lower = reader.count()
        for index in range(lower + 1):
            if reader.take(reader.count()) != crate.encode():
                raise ValueError(f'wrong proof crate name in {path}')
            start = reader.pos
            reader.unit(inventory)
            unit = data[start:reader.pos]
            yield Unit(path, start, unit)
            if index < lower:
                reader.lower(index)


def objects(proof_dir):
    """Return the ordered Rattle object inputs and Darwin runtime directory."""
    rows = (proof_dir / 'objects.tsv').read_text().splitlines()
    if not rows or not re.fullmatch(r'runtime\t[^\t]+', rows[-1]):
        raise ValueError('expected final runtime row')
    crates = {}
    for line in rows[:-1]:
        kind, crate, folder = line.split('\t')
        if (kind != 'crate' or not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_-]*', crate)
                or crate in crates or not folder):
            raise ValueError('invalid or repeated proof crate')
        crates[crate] = Path(folder)
    if not crates:
        raise ValueError('missing replay crates')
    return crates, Path(rows[-1].split('\t')[1])


def load(proof_dir):
    # rattle-prove uses dependencies first. A sliced crate has a seven-byte
    # typing success marker and contributes the original theorem instead.
    crates, _ = objects(proof_dir)
    result, inventory = [], {}
    version = None
    for crate, root in crates.items():
        with (root / (crate + '.rto')).open('rb') as handle:
            match = re.fullmatch(rb'rattle ([0-9a-f]{16}) object\n', handle.readline(64))
        if not match or version not in (None, match[1]):
            raise ValueError('inconsistent proof-driver object versions')
        version = match[1]
        path = root / (crate + '.typing')
        if path.stat().st_size == 7:
            if path.read_bytes() != b'passed\n':
                raise ValueError('invalid sliced crate marker')
            path = root / (crate + '.theorem')
        result.extend(units(path, version, crate, inventory))
    if not result:
        raise ValueError('missing replay crates')
    # The verdict serializes the linked layers in reverse traversal order.
    return result[::-1]
