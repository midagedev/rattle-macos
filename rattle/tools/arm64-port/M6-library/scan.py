# SPDX-License-Identifier: Apache-2.0
"""Count repeated AST fragments across distinct libraries and join unique named candidates to MIR."""
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import json
import re
import sys

here = Path(__file__).resolve().parent
sys.path[:0] = [str(here.parent/"M6-ast"), str(here.parent/"M6-reuse")]
from measure import bodies
from mir import functions
from check import regions, canonical


def digest(data):
    return sha256(data).digest()[:16]


def fragments(rows, limit=8):
    stack = []
    for i in reversed(range(len(rows))):
        form, token, raw, count = rows[i]
        children = [stack.pop() for _ in range(count)]
        size = int(form != 1) + sum(s for _, s in children)
        end = children[-1][0] if children else i+1
        stack.append((end, size))
        if size >= limit:
            yield i, end, size
    if len(stack) != 1:
        raise ValueError("malformed AST")


def fingerprint(rows, slots):
    names = {}
    return repr([(f, t, names.setdefault((t, r), len(names))
                  if slots and f == 0 and t in (0, 2) else r, c)
                 for f, t, r, c in rows]).encode()


class Cross:
    def __init__(self):
        self.keys = defaultdict(dict)
        self.seen = defaultdict(set)

    def intern(self, key, lib):
        bucket = self.keys[digest(key)]
        idx = bucket.setdefault(key, len(self.seen))
        self.seen[idx].add(lib)
        return idx


def parse(probe, library):
    files = sorted(library.glob("*/src/**/*.rt"))
    for path in files:
        lib = path.relative_to(library).parts[0]
        src = path.read_bytes()
        for off, rows, spans in bodies(probe, [path], locations=True):
            # Unique simple names only. This is a candidate join, never binding resolution.
            m = re.search(rb"\bfn\s+(\w+)\b[^{};]*$", src[max(0,off-4096):off])
            name = m[1].decode() if m else None
            yield lib, name, rows


def scan(probe, library):
    idx = Cross()
    owners = []
    total = 0
    libs = Counter()
    for lib, name, rows in parse(probe, library):
        libs[lib] += 1
        total += sum(f != 1 for f, *_ in rows)
        nodes = []
        for i, end, size in fragments(rows):
            pair = tuple(idx.intern(fingerprint(rows[i:end], mode), lib) for mode in (False, True))
            nodes.append((i, end, size, pair))
        owners.append((lib, name, nodes[::-1]))
    print("Parsed", dict(libs), "nodes", total, flush=True)
    for minimum in (8, 32):
        for mode in (0, 1):
            hits = whole = 0
            for lib, name, nodes in owners:
                stop = 0
                for i, end, size, pair in nodes:
                    if i >= stop and size >= minimum and len(idx.seen[pair[mode]]) > 1:
                        hits += size
                        whole += size if not i else 0
                        stop = end
            print(minimum, ("exact", "slots")[mode], hits, "whole", whole,
                  f"{hits/total:.2%}", flush=True)
    return owners


def join(owners, packed):
    freq = Counter((lib, name) for lib, name, _ in owners if name)
    roots = {(lib, name): nodes for lib, name, nodes in owners
             if name and freq[lib, name] == 1 and nodes}
    items = Counter()
    joins = {}
    ix = Cross()
    counts = Counter()
    manifest = json.loads((packed/"manifest.json").read_text())
    groups = defaultdict(set)
    templates = defaultdict(set)
    for lib in sorted({lib for lib, _, _ in owners}):
        path = packed/(lib+".mir")
        if not path.exists():
            print("No MIR", lib)
            continue
        if manifest["files"][lib]["mir"] != sha256(path.read_bytes()).hexdigest():
            raise ValueError(("changed MIR", path))
        for _, name, raw, fn in functions(path):
            counts["functions"] += 1
            owner = lib, name.split("::")[-1]
            items[owner] += 1
            whole = ix.intern(b"body"+raw, lib)
            groups["body", whole].add((lib, name))
            trees = set()
            for tree, size, call in regions(fn):
                if call:
                    continue
                key = canonical(tree, "exact")
                slot = canonical(tree, "constants")
                exact = ix.intern(b"expr"+key, lib)
                trees.add(exact)
                groups["expr", exact].add((lib, name))
                templates[slot].add((lib, name))
            if owner in roots:
                joins[owner] = whole, trees
    for label in ("body", "expr"):
        shared = [v for (kind, idx), v in groups.items() if kind == label and len(ix.seen[idx]) > 1]
        print(label, "cross-library MIR groups", len(shared), "owners", len(set().union(*shared)))
    common = {key: group for key, group in templates.items() if len({lib for lib, _ in group}) > 1}
    print("MIR constant templates", len(common), "owners", len(set().union(*common.values())))
    counts["unique names"] = sum(items[k] == 1 for k in joins)
    print(dict(counts), flush=True)
    for mode in (0, 1):
        syntax = defaultdict(set)
        direct = defaultdict(set)
        expressions = defaultdict(set)
        for key, (whole, trees) in joins.items():
            if items[key] != 1:
                continue
            lib, name = key
            for i, _, size, pair in roots[key]:
                ast = pair[mode]
                syntax[ast].add(key)
                if not i:
                    direct[ast, whole].add(key)
                for t in trees:
                    expressions[ast, t].add(key)
        for label, groups in (("AST", syntax), ("whole body AST + packed MIR", direct),
                              ("AST + same MIR expression in owner", expressions)):
            matches = [g for g in groups.values() if len({k[0] for k in g}) > 1]
            print(("exact", "slots")[mode], label, len(matches), "groups",
                  len(set().union(*matches)), "owners", flush=True)
            if label != "AST":
                for group in sorted(matches, key=lambda g: (-len(g), sorted(g)))[:3]:
                    print(sorted(group)[:5], flush=True)
    return common


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        raise SystemExit("usage: scan.py AST_PROBE MIR_DIRECTORY [INDEX.json]")
    packed = Path(sys.argv[2])
    common = join(scan(sys.argv[1], here.parents[2]/"library"), packed)
    if len(sys.argv) == 4:
        output = Path(sys.argv[3])
        plans = [{"fingerprint": digest(k).hex(), "key": k.decode(), "owners": sorted(v)}
                 for k, v in sorted(common.items())]
        with output.open("x") as f:
            json.dump({"schema": 1, "target": "aarch64-macos",
                       "compiler": json.loads((packed/"manifest.json").read_text())["compiler"],
                       "templates": plans}, f, indent=2)
            f.write("\n")
