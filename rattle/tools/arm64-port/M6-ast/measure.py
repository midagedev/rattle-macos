# SPDX-License-Identifier: Apache-2.0
"""Count non-overlapping Rattle AST matches in previously seen bodies."""
from pathlib import Path
import subprocess
import sys


def bodies(probe, paths, locations=False):
    for path in paths:
        source = path.read_bytes()
        output = subprocess.check_output([probe, path], text=True)
        if not output.startswith("file\n"):
            raise ValueError(path)
        rows = []
        for line in output.splitlines()[1:]:
            if not line:
                continue
            if line.startswith("body "):
                if rows:
                    yield (offset, rows, spans) if locations else rows
                rows = []
                offset = int(line.split()[1])
                spans = []
                if source[offset:offset+1] != b"{":
                    raise ValueError((path, offset))
                continue
            form, token, start, size, count = map(int, line.split())
            raw = source[offset+start:offset+start+size] if form == 0 else b""
            if form == 0 and len(raw) != size:
                raise ValueError((path, offset, start))
            spans.append((offset+start, offset+start+size))
            rows.append((form, token, raw, count))
        if rows:
            yield (offset, rows, spans) if locations else rows


class Index:
    def __init__(self, holes, minimum, slots=False):
        self.slots = slots
        self.holes = holes
        self.minimum = minimum
        self.keys = {}
        self.seen = set()
        self.total = self.covered = self.whole = self.parts = self.matches = 0

    def add(self, rows):
        stack = []
        spans = {}
        for i in reversed(range(len(rows))):
            form, token, raw, count = rows[i]
            children = [stack.pop() for _ in range(count)]
            size = int(form != 1) + sum(c[1] for c in children)
            end = children[-1][2] if children else i+1
            if form == 0 and token in self.holes:
                raw = None
            key = form, token, raw, tuple(c[0] for c in children)
            ident = self.keys.setdefault(key, len(self.keys))
            stack.append((ident, size, end))
            if size >= self.minimum:
                if self.slots:
                    names = {}
                    pattern = tuple(names.setdefault((t, r), len(names))
                                    for f, t, r, _ in rows[i:end] if f == 0 and t in self.holes)
                    spans[i] = ((ident, pattern), size, end)
                else:
                    spans[i] = stack[-1]
        if len(stack) != 1:
            raise ValueError("malformed tree")
        self.total += stack[0][1]
        stop = 0
        for i in sorted(spans):
            ident, size, end = spans[i]
            if i >= stop and ident in self.seen:
                self.covered += size
                self.matches += 1
                if i == 0:
                    self.whole += size
                else:
                    self.parts += size
                stop = end
        self.seen.update(s[0] for s in spans.values())


if __name__ == "__main__":
    paths = sorted({path for name in sys.argv[2:] for path in Path(name).rglob("*.rt")})
    indexes = [(mode, Index(holes, limit, mode == "slots")) for limit in (8, 32)
               for mode, holes in [("exact", ()), ("numbers", (2,)), ("slots", (0, 2)), ("names+numbers", (0, 2))]]
    count = 0
    for rows in bodies(sys.argv[1], paths):
        count += 1
        for _, index in indexes:
            index.add(rows)
    print(len(paths), "files", count, "bodies")
    for mode, index in indexes:
        print(index.minimum, mode, index.total, "nodes", index.whole, "whole", index.parts,
              "fragment", index.matches, "matches", f"{100*index.covered/index.total:.2f}%")
