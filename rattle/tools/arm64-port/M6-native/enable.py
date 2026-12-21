#!/usr/bin/env python3
"""Patch only a scratch copy of an M6-mir build."""
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
work = Path(sys.argv[1]).resolve()
root = work / "tree/rattle"
manifest = work / "tree.crates"
src = root / "compiler/backend/codegen/src"
if (root / "../.git").exists() or root.resolve() != root or str(root) not in manifest.read_text():
    raise SystemExit("expected an isolated, repathed archive")
if (src / "native.rt").exists():
    raise SystemExit("already enabled")

def patch(path, marker, changes):
    head, suffix = path.read_text().split(marker)
    for old, new in changes:
        if suffix.count(old) != 1:
            raise ValueError((path, old))
        suffix = suffix.replace(old, new)
    path.write_text(head + marker + suffix)

patch(src / "linked.rt", "pub fn mac_beside(", [
    ("(link::Rope, Unlinked)", "(link::Rope, Unlinked, usize)"),
    ("(entry, definitions, first)", "(entry, mut definitions, first)"),
    ("let mut batches", "let selected = crate::native::replace(crates, &mut definitions, limits);\n    let mut batches"),
    ("Ok((executable, unlinked))", "Ok((executable, unlinked, selected))")])
patch(root / "compiler/backend/build/src/generate.rt", "fn mac_object(", [
    ("(bytes, unlinked)", "(bytes, unlinked, selected)"),
    ("count_offered(generator, crates)", "count_offered(Generator::Optimizing, crates)"),
    ("optimized: report.optimized", "optimized: selected")])
patch(root / "compiler/cli/rattle/src/build/whole.rt", "experimental ARM64 O3 MIR:", [
    ('baseline emission, 0 optimized machine functions",\n            built.rewrites',
     'native selection, {} optimized machine functions",\n            built.rewrites, built.optimized')])
patch(src / "lib.rt", "mod callees;", [("mod code;", "mod native;\nmod adapter;\nmod select;\nmod code;")])
(src / "native.rt").write_bytes((here / "native.rt").read_bytes())
(src / "select.rt").write_bytes((here / "../M6-o3/select.rt").read_bytes())
adapter = (here / "../M6-abi/adapter.rt").read_text()
(src / "adapter.rt").write_text(adapter.replace(", wrong: bool", "").replace("if wrong { 1 } else { 0 }", "0"))
rows = manifest.read_text().splitlines()
for i, line in enumerate(rows):
    if line.startswith("codegen "):
        rows[i] += " to_mid mid mid_func ids machine arm64_encode o3_load o3_eval"
for line in (here / "../M6-o3/crates").read_text().splitlines():
    if line.startswith(("o3_load ", "o3_eval ")):
        rows.append(line.replace("../../../", str(root) + "/"))
# selfbuild expects dependencies before their consumers.
entries = {row.split()[0]: row for row in rows}
ordered = {}
def visit(name):
    if name in ordered:
        return
    for dep in entries[name].split()[2:]:
        visit(dep)
    ordered[name] = entries[name]
for name in entries:
    visit(name)
manifest.write_text("\n".join(ordered.values()) + "\n")
