# SPDX-License-Identifier: Apache-2.0
"""Find repeated MIR functions and bounded def-use subtrees across functions."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import mir

MODES = ("exact", "constants", "integers", "callees", "all")
SCALARS = ("Bool", "Int", "Usize", "Isize")


def canonical(tree, mode):
    slots = defaultdict(dict)

    def slot(kind, value):
        return (kind, slots[kind].setdefault(value, len(slots[kind])))

    def walk(node):
        if not isinstance(node, tuple):
            return node
        if node[0] == "Input":
            return ("Input", slot("local", node[1]), walk(node[2]))
        if node[0] == "Ty" and node[1] in SCALARS[1:] and mode in ("integers", "all"):
            return slot("integer", node)
        if node[0] == "Operand" and node[1] in ("Constant", "WideConstant") and mode in ("constants", "all"):
            return (node[0], node[1], walk(node[2]), slot("literal", node[3]))
        if node[:2] == ("FunctionRef", "Function") and mode in ("callees", "all"):
            return (node[0], node[1], slot("callee", node[2]), walk(node[3]))
        return tuple(walk(item) for item in node)

    return repr(walk(tree)).encode()


def nested(node):
    if isinstance(node, tuple):
        if node[0] == "Body":
            yield node
        elif node[:2] != ("Statement", "WithWitness"):
            for child in node:
                yield from nested(child)


def regions(function):
    # Locals are numbered from parameters, then variables. Inside WithWitness
    # additional locals and terms enter scope. Skip that body entirely.
    types = function[3][1:] + function[5][1:]

    def block(body):
        known = {}
        for statement in body[1:]:
            for child in nested(statement):
                yield from block(child)
            tag = statement[1]
            if tag not in ("Assign", "Call"):
                known.clear()
                continue
            dst = statement[2][1]
            ty = types[dst]
            if ty[1] not in SCALARS:
                known.clear()
                continue
            rhs = statement[3]
            if rhs[:2] == ("Rvalue", "Operand"):
                # Forward scalar aliases, including literals, at zero cost.
                operand = rhs[2]
                if operand[1] == "Copy":
                    source = operand[2][1]
                    if types[source] != ty:
                        raise ValueError("inconsistent scalar copy")
                    known[dst] = known.get(source, (("Input", source, ty), 0, False))
                else:
                    known[dst] = (operand, 0, False)
                continue
            if tag == "Call":
                if rhs[:2] != ("FunctionRef", "Function") or rhs[3] != ("*GenericArg",):
                    known.clear()
                    continue
                operands = statement[4][1:]
                head = ("Call", ty, rhs)
            elif rhs[1] in ("Binary", "Unary", "Cast", "TruncatingCast", "BitCast"):
                if any(t[0] == "Ty" and t[1] not in SCALARS for t in rhs[2:]):
                    known.clear()
                    continue
                operands = tuple(x for x in rhs[2:] if x[0] == "Operand")
                head = (rhs[1], ty, *(x for x in rhs[2:] if x[0] != "Operand"))
            else:
                known.clear()
                continue
            size = 1
            has_call = tag == "Call"
            args = []
            for arg in operands:
                if arg[1] == "Copy":
                    source = arg[2][1]
                    if types[source][1] not in SCALARS:
                        break
                    expression, nodes, call = known.get(source, (("Input", source, types[source]), 0, False))
                    size += nodes
                    has_call |= call
                    args.append(expression)
                elif arg[2][1] in SCALARS:
                    args.append(arg)
                else:
                    break
            else:
                if size <= 12:
                    if tag == "Call":
                        known.clear()
                    result = ((*head, *args), size, has_call)
                    known[dst] = result
                    if size >= 2:
                        yield result
                    continue
            known.clear()

    yield from block(function[-1])


class Index:
    def __init__(self, digest=lambda key: sha256(key).digest()[:16]):
        self.digest = digest
        self.buckets = defaultdict(dict)

    def add(self, key, owner):
        # Matching a short index key alone is insufficient.
        bucket = self.buckets[self.digest(key)]
        bucket.setdefault(key, Counter())[owner] += 1

    def stats(self):
        groups = [counts for bucket in self.buckets.values() for counts in bucket.values()]
        shared = [c for c in groups if len(c) > 1]
        return dict(total=sum(map(sum_counts, groups)), distinct=len(groups),
                    shared_groups=len(shared), shared_occurrences=sum(map(sum_counts, shared)),
                    owner_reuses=sum(len(c)-1 for c in shared),
                    collisions=len(groups)-len(self.buckets))


def sum_counts(counts):
    return sum(counts.values())


def measure(items):
    names = {key: name for key, name, _, _ in items}
    if len(names) != len(items):
        raise ValueError("duplicate MIR function ID")
    report = dict(packed_bytes=sum(len(row[2]) for row in items),
                  unique_packed_bytes=sum(map(len, {row[2] for row in items})))
    for mode in MODES:
        whole = Index()
        pure = Index()
        deep = Index()
        calls = Index()
        for key, _, raw, f in items:
            whole.add(raw if mode == "exact" else canonical(f, mode), key)
            for tree, size, with_call in regions(f):
                data = canonical(tree, mode)
                if with_call:
                    calls.add(data, key)
                else:
                    pure.add(data, key)
                    if size >= 3:
                        deep.add(data, key)
        if mode in ("exact", "constants"):
            examples = [(len(group), data.decode(), sorted(names[k] for k in group)[:6])
                        for bucket in deep.buckets.values() for data, group in bucket.items()
                        if len(group) > 1]
            report["examples_"+mode] = sorted(examples, reverse=True)[:3]
        report[mode] = dict(functions=whole.stats(), expressions=pure.stats(),
                            deep=deep.stats(), calls=calls.stats())
    return report


def run(folder, focus, unique=False):
    manifest = json.loads((folder/"manifest.json").read_text())["files"]
    if len(manifest) != 17:
        raise ValueError("missing 17-crate manifest")
    items = []
    versions = set()
    for name in sorted(manifest):
        if focus and name not in ("assembler", "arm64_encode", "compact"):
            continue
        file = folder/(name+".mir")
        data = file.read_bytes()
        if sha256(data).hexdigest() != manifest[name]["mir"]:
            raise ValueError(f"{name} MIR changed")
        versions.add(data[:28])
        items.extend(mir.functions(file))
    if len(versions) != 1:
        raise ValueError("mixed compiler versions")
    if unique:
        items = list({item[2]: item for item in items}.values())
    return measure(items)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--focus", action="store_true")
    parser.add_argument("--unique", action="store_true", help="one owner per exact packed function")
    args = parser.parse_args()
    print(json.dumps(run(args.folder, args.focus, args.unique), indent=2))
