# SPDX-License-Identifier: Apache-2.0
"""Read the reviewed program_test comprehensions in the pinned upstream archive."""
import ast
from pathlib import Path

# These lists name source stems and use <stem>.stdout when output is set.
LISTS = {
    "expansion", "library/collections", "library/iterators", "library/operators",
    "library/sequences", "library/slice_blocks", "library/threads", "library/threads/dialect",
    "library/trees",
}
GLOBS = {
    "dialect/panics", "language/futures/aborts", "language/futures/stack",
    "library/integers/mixed_signs", "library/pointers",
}


def cases(folder, label, line, kw):
    package = label.split(":")[0]
    if package not in LISTS | GLOBS | {"library/formatting"} or "name" not in kw:
        return []
    tree = ast.parse((folder / "BUILD.bazel").read_text())
    loops = [node for node in ast.walk(tree) if isinstance(node, ast.ListComp)
             and isinstance(node.elt, ast.Call) and node.elt.lineno == line]
    if not loops:
        return []
    loop, = loops
    clause, = loop.generators
    if clause.ifs or set(kw) - {"name", "root", "srcs", "output", "status", "interpret",
                               "const_eval", "proved", "optimize_too", "deps"}:
        raise ValueError(label)
    deps = ast.literal_eval(kw["deps"]) if "deps" in kw else []
    if deps not in ([], ["//library/std"]):
        raise ValueError(label)
    it = clause.iter
    rows = []
    if package in LISTS:
        if package == "library/trees":
            roots = ast.literal_eval(it)
        else:
            extension = ast.literal_eval(kw["root"].right)
            roots = [name + extension for name in ast.literal_eval(it)]
        rows = [(root, 0) for root in roots]
    elif package in GLOBS:
        if it.func.id != "glob" or any(k.arg != "exclude" for k in it.keywords):
            raise ValueError(label)
        excluded = {v for k in it.keywords for v in ast.literal_eval(k.value)}
        roots = {p.name for pattern in ast.literal_eval(it.args[0]) for p in folder.glob(pattern)}
        status = {"PANICKED": 132, "OVERFLOWED": 133}[kw["status"].id] if "status" in kw else 0
        rows = [(root, status) for root in sorted(roots - excluded)]
    else:
        items = it.func.value
        for key, value in zip(items.keys, items.values):
            status = 132 if isinstance(value, ast.Name) and value.id == "PANICKED" else ast.literal_eval(value)
            rows.append((ast.literal_eval(key) + ".rt", status))
    result = []
    for root, status in rows:
        name = Path(root).stem
        case = dict(name=name, root=root, status=status, deps=deps)
        if "output" in kw:
            case["output"] = name + ".stdout"
        result.append(case)
    return result
