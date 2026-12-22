# SPDX-License-Identifier: Apache-2.0
"""Propose explicit static syntax trees. The native MIR parser checks each tree."""
from pathlib import Path


def listing(items):
    return '[ ' + ', '.join(map(str, items)) + ' ]' if items else '[]'


class Packed:
    def __init__(self, data):
        self.data = memoryview(data)

    def take(self, n=1):
        if n > len(self.data):
            raise ValueError('short static payload')
        value, self.data = self.data[:n], self.data[n:]
        return value

    def number(self, n=1):
        return int.from_bytes(self.take(n), 'little')

    def small(self):
        n = self.number()
        return self.number(4) if n == 255 else n

    def finish(self):
        if self.data:
            raise ValueError('unread static payload')

    def items(self, read):
        n = self.small()
        if not n:
            return []
        chunk = Packed(self.take(self.number(4)))
        items = [read(chunk) for _ in range(n - 1)]
        chunk.finish()
        return items

    def ty(self):
        k = self.number()
        if k < 6:
            return ('unit', 'bool', 'usize', 'isize', 'raw_pointer', 'non_null')[k]
        if k == 6:
            tag = self.number()
            if tag < 10:
                return "(int " + ("u8","u16","word","long","wide","i8","i16","i32","i64","i128")[tag] + ")"
        if k == 9:
            return f'(generic {self.small()})'
        raise ValueError('unsupported static type', k)

    def term(self):
        k = self.number()
        if k == 0:
            return f'type_term {self.ty()}'
        if k == 1:
            return f'type_term (array {self.ty()} {self.number(8)})'
        if k == 4:
            return f'named_term {self.number(8)} {listing(self.items(Packed.small))}'
        if k == 5:
            return f'const_term {self.number(8)}'
        if k == 6:
            return f'array_term {self.small()} {self.small()}'
        raise ValueError('unsupported static term', k)

    def constant(self):
        k = self.number()
        ty = self.ty()
        if k == 0:
            tag = self.number()
            if tag == 0:
                bits = self.small()
            elif tag in (1, 2):
                bits = self.number(8 * tag)
            else:
                raise ValueError('unsupported scalar encoding')
            return f'(scalar_constant {ty} {bits})'
        if k == 1:
            variant = self.small()
            fields = 'no_constants'
            for child in reversed(self.items(Packed.constant)):
                fields = f'(next_constant {child} {fields})'
            return f'(aggregate_constant {ty} {variant} {fields})'
        if k == 5:
            n = self.number(8)
            child, = self.items(Packed.constant)
            return f'(repeat_constant {ty} {n} {child})'
        raise ValueError('unsupported static constant', k)

    def static(self, key):
        if self.number() != 3 or self.number(8) != int.from_bytes(key, 'little'):
            raise ValueError('static ID mismatch')
        terms, ty, initial = listing(self.items(Packed.term)), self.ty(), self.constant()
        flag = ('false', 'true')[self.number()]
        self.finish()
        return f"record {{ id = {int.from_bytes(key, 'little')}; terms = {terms}; type = {ty}; initial = {initial}; writable = {flag} }}"


def render(data, directory):
    groups, offsets = directory(data)
    trees = []
    for key, (kind, _, _, start) in offsets.items():
        if kind == 'declaration' and data[start] == 3:
            size = int.from_bytes(data[start-4:start], 'little')
            trees.append(Packed(data[start:start+size]).static(key))
    template = Path(__file__).with_name('NativeStatics.antt').read_text()
    return template.replace('GROUPS', groups).replace('TREES', listing(trees))
