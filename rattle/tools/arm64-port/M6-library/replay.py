# SPDX-License-Identifier: Apache-2.0
"""Revalidate a saved candidate index on a fresh MIR input."""
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import json
import sys

from scan import digest, functions, regions, canonical


def load_index(data, compiler, fingerprint=digest):
    if (data["schema"], data["target"], data["compiler"]) != (1, "aarch64-macos", compiler):
        raise ValueError("wrong index version, target or compiler")
    buckets = defaultdict(set)
    for row in data["templates"]:
        key = row["key"].encode()
        tag = fingerprint(key).hex()
        if tag != row["fingerprint"] or key in buckets[tag]:
            raise ValueError("corrupt or duplicate template")
        buckets[tag].add(key)
    return buckets


def replay(index, packed):
    manifest = json.loads((packed/"manifest.json").read_text())
    db = load_index(json.loads(index.read_text()), manifest["compiler"])
    matched = defaultdict(set)
    for path in sorted(packed.glob("*.mir")):
        if manifest["files"][path.stem]["mir"] != sha256(path.read_bytes()).hexdigest():
            raise ValueError(("changed MIR", path))
        for _, name, _, fn in functions(path):
            for tree, size, call in regions(fn):
                if call:
                    continue
                key = canonical(tree, "constants")
                if key in db.get(digest(key).hex(), ()):
                    matched[key].add((path.stem, name))
    print(len(matched), "matched keys in", len(set().union(*matched.values())), "owners")
    print("Distinct crates", sorted({lib for group in matched.values() for lib, _ in group}))
    return matched


if __name__ == "__main__":
    replay(Path(sys.argv[1]), Path(sys.argv[2]))
