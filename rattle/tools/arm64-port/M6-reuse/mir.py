# SPDX-License-Identifier: Apache-2.0
"""Read Function payloads from compiler MIR. Match this checkout's derived Pack field order."""
from pathlib import Path
import re
import sys

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "M7-mir-step"))
from boundary import Reader, checked
sys.path.pop(0)


def schema():
    # These data definitions use only tuples of simple fields, lists and Option.
    # No source evaluation. Stop on a field syntax the reader doesn't know.
    forms = {}
    for file in ("ty", "item", "body", "operator", "rvalue"):
        text = (here.parents[2]/"compiler/mir/src"/(file+".rt")).read_text()
        text = re.sub(r"//[^\n]*", "", text).replace("<'a>", "")
        text = re.sub(r"List<'a, (\w+)>", r"*\1", text)
        text = re.sub(r"Option<(\w+)>", r"?\1", text)
        for kind, name, fields in re.findall(r"pub (struct|enum) (\w+) \{([^{}]*)\}", text):
            if kind == "struct":
                if name in {"Generics", "Function", "Place", "Arm"}:
                    forms[name] = (False, [(name, re.findall(r"pub \w+: ([*?]?\w+),", fields))])
                continue
            variants = []
            for line in fields.strip().splitlines():
                if not line.strip():
                    continue
                m = re.fullmatch(r"(\w+)(?:\(([\w*?, ]+)\))?,", line.strip())
                if not m:
                    break
                variants.append((m[1], m[2].split(", ") if m[2] else []))
            else:
                forms[name] = (True, variants)
    return forms


FORMS = schema()


class Packed(Reader):
    def node(self, kind):
        if kind == "Body" or kind.startswith("*"):
            count = self.count()
            if not count:
                return (kind,)
            end = self.number(4) + self.pos
            child = "Statement" if kind == "Body" else kind[1:]
            items = tuple(self.node(child) for _ in range(count-1))
            if end != self.pos or not items:
                raise ValueError((kind, count, end, self.pos))
            return (kind, *items)
        if kind in ("u32", "Local", "TermIndex"):
            return (kind, self.count())
        if kind in ("ItemId", "u64"):
            return (kind, self.number(8))
        if kind == "u128":
            tag = self.number(1)
            return (kind, self.count() if tag == 0 else self.number({1: 8, 2: 16}[tag]))
        if kind == "SystemCall":
            return (kind, self.take(self.number(4)).hex())
        if kind == "bool" or kind.startswith("?"):
            flag = self.number(1)
            if flag > 1:
                raise ValueError("invalid flag")
            if kind == "bool" or not flag:
                return (kind, flag)
            return (kind, flag, self.node(kind[1:]))
        tagged, choices = FORMS[kind]
        tag = self.number(1) if tagged else 0
        if tag >= len(choices):
            raise ValueError((kind, tag, self.pos))
        name, fields = choices[tag]
        return (kind, name, *(self.node(field) for field in fields))


def count(value):
    return bytes([value]) if value < 255 else b"\xff" + value.to_bytes(4, "little")


def encode(node):
    """Independent round-trip of all bytes, including nested list lengths."""
    kind = node[0]
    if kind == "Body" or kind.startswith("*"):
        if len(node) == 1:
            return b"\0"
        data = b"".join(encode(x) for x in node[1:])
        return count(len(node)) + len(data).to_bytes(4, "little") + data
    value = node[1]
    if kind in ("u32", "Local", "TermIndex"):
        return count(value)
    if kind in ("ItemId", "u64"):
        return value.to_bytes(8, "little")
    if kind == "u128":
        if value < 2**32:
            return b"\0" + count(value)
        if value < 2**64:
            return b"\1" + value.to_bytes(8, "little")
        return b"\2" + value.to_bytes(16, "little")
    if kind == "SystemCall":
        raw = bytes.fromhex(value)
        return len(raw).to_bytes(4, "little") + raw
    if kind == "bool" or kind.startswith("?"):
        prefix = bytes([value])
    else:
        tagged, forms = FORMS[kind]
        index = next(i for i, (name, _) in enumerate(forms) if name == value)
        prefix = bytes([index]) if tagged else b""
    return prefix + b"".join(encode(x) for x in node[2:])


def functions(file):
    data = file.read_bytes()
    if not re.fullmatch(rb"rattle [a-f0-9]{16} mir\n", data[:28]):
        raise ValueError("expected a compiler MIR envelope")
    reader = Reader(data)
    reader.take(28)
    checked(reader.take(reader.number(8)))
    checked(reader.take(12))
    unit = Reader(checked(data[reader.pos:]))
    items = {}
    unit.unit(items)
    for _ in range(unit.count()):
        unit.take(unit.count()).decode()  # foreign names
    unit.finish()
    for key, (kind, name, raw) in items.items():
        if kind == "function":
            r = Packed(raw)
            try:
                tree = r.node("Function")
                r.finish()
                if encode(tree) != raw:
                    raise ValueError("MIR failed byte-for-byte round trip")
            except Exception as e:
                raise ValueError((file, name, r.pos, len(raw))) from e
            yield key, name.decode(), raw, tree


if __name__ == "__main__":
    for f in sorted(Path(sys.argv[1]).glob("*.mir")):
        print(f.name, sum(1 for _ in functions(f)), flush=True)
