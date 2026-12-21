# SPDX-License-Identifier: Apache-2.0
"""Check crossing-set invariants and optionally replay the staged loops."""
import argparse
import ast
import json
import os
from pathlib import Path
import subprocess
import tempfile

here = Path(__file__).resolve().parent


def algorithms():
    # Read the patch literals without staging a compiler or executing enable.py.
    src = ast.parse((here.parent/"M6-native/enable.py").read_text())
    strings = [n.value for n in ast.walk(src) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    roots, = [s for s in strings if "pub fn mac_roots(" in s]
    metadata, = [s for s in strings if "pub fn mac_reached(" in s]
    body = (here.parents[2]/"compiler/backend/bodies/src/bodies.rt").read_text()
    reach = body[body.index("fn reached_in("):].split("\n}", 1)[0] + "\n}"
    entry = roots[roots.index("if matches!(crossing.role(), foreign::Role::Entry)"):roots.index("crossings.push")]
    loops = roots[roots.index("if crossings.is_empty()"):]
    remove = metadata[metadata.index("pub fn remove_mac_metadata"):metadata.index("pub fn refresh_mac_summaries")]
    return {"ENTRY": entry, "ROOTS": loops, "REMOVE": remove, "REACH": reach}, metadata


def check_binding(parts, metadata):
    anchors = [
        "it.refresh_mac_summaries();", "let reached = Bodies::mac_reached(",
        "let mut hosted = roots.len() > 1;", "if reached.contains(&crossing.function())",
        "if !hosted { return roots; }", "foreign::Role::ThreadEnd", "roots.push(crossing.function());",
        "let live = Bodies::mac_reached(", "foreign::Role::Import | foreign::Role::ShimImport",
        "let Some(name) = crossing.symbol()", "let set = if live.contains(&id) { &mut kept } else { &mut dropped };",
        "set.insert(object::foreign_id(name.as_str()));", "set.insert(object::foreign_id(adapter.as_str()));",
        "if live.contains(&id)", "roots.push(id);", "roots.push(constant);", "unused.insert(constant);",
        "it.remove_mac_metadata(&unused, &dropped, &kept);",
    ]
    tail = parts["ROOTS"]
    for anchor in anchors:
        tail = tail[tail.index(anchor) + len(anchor):]
    for source, required in [
        (parts["ENTRY"], "foreign::Role::Entry) && crossing.symbol().is_some()"),
        (metadata, "if let Declaration::Static(_) = declared.declaration.get()"),
        (metadata, "roots.push(declared.id);"),
        (metadata, "reached_in(crates, roots, Visible::All)"),
        (parts["REMOVE"], "!dropped.contains(&id) || kept.contains(&id)"),
        (parts["REMOVE"], "!unused.contains(&it.id)"),
        (parts["REACH"], "function.add_mentioned(visible, &mut pending);"),
        (parts["REACH"], "declared.add_reachable(&mut pending);"),
    ]:
        if required not in source:
            raise ValueError(required)


def change(text, before, after):
    if text.count(before) != 1:
        raise ValueError(before)
    return text.replace(before, after)


def harness(root, parts):
    code = (here/"harness.rs").read_text()
    for marker, snippet in parts.items():
        code = change(code, "// " + marker, snippet)
    variants = [
        ("!dropped.contains(&id) || kept.contains(&id)", "!dropped.contains(&id)"),
        ("let set = if live.contains", "let set = if reached.contains"),
        ("foreign::Role::ThreadEnd) {", "foreign::Role::ThreadEnd) && false {"),
        ("set.insert(object::foreign_id(adapter.as_str()));", ""),
    ]
    for i, mutation in enumerate([None] + variants):
        (root/"test.rs").write_text(change(code, *mutation) if mutation else code)
        subprocess.run(["rustc", "--edition=2024", "-Aunused", "test.rs", "-o", "trial"], cwd=root, check=True, timeout=60)
        run = subprocess.run([root/"trial"], cwd=root, timeout=15, text=True, stderr=subprocess.PIPE)
        if (not i and run.returncode) or (i and (run.returncode != 101 or "assertion" not in run.stderr)):
            raise ValueError((mutation, run.stderr))
    print("64 hosted/unhosted graphs passed, 4 loop mutations rejected")


def proofs(root):
    project = json.loads((here/"antt-project.json").read_text())
    project["mounts"] = {k: str((here/v).resolve()) for k, v in project["mounts"].items()}
    (root/"antt-project.json").write_text(json.dumps(project))
    source = (here/"src/Lib.antt").read_text()
    file = root/"src/Lib.antt"
    file.parent.mkdir()
    file.write_text(source)
    cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-advice", "src/Lib.antt"]
    subprocess.run(cmd + ["--no-cache"], cwd=root, timeout=120, check=True)
    for before, after, target in [
        ("not (collect live false ws key) || collect live true ws key", "not (collect live false ws key)", "exact"),
        ("eqb w.symbol key || eqb w.adapter key", "eqb w.symbol key", "shared"),
        ("eqb w.symbol key || eqb w.adapter key", "eqb w.adapter key", "shared"),
        ("(initial i || cleanup i)", "(initial i && cleanup i)", "hosted"),
        ("(edge a i ≡ true)", "(edge i a ≡ true)", "follow"),
        ("live b ≡ true\n\nabbrev pub Walk", "live a ≡ true\n\nabbrev pub Walk", "follow"),
        ("cleanup root ≡ true →\n    Walk edge root route w.function → Member w ws → first",
         "cleanup root ≡ false →\n    Walk edge root route w.function → Member w ws → first", "cleanup-only"),
        ("(Pending tail i || edge h i)", "(Pending tail i || edge i h)", "expand"),
        ("eqb h i || seen i", "seen i", "expand"),
        ("seen h ≡ true →", "seen h ≡ false →", "skip-seen"),
        ("Open edge initial cleanup seen [] → Seeded", "Open edge initial cleanup seen (1 ∷ []) → Seeded", "finish-search"),
    ]:
        file.write_text(change(source, before, after))
        run = subprocess.run(cmd, cwd=root, timeout=120, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if run.returncode != 1 or f"in `{target}`" not in run.stdout:
            raise ValueError((target, run.stdout[:500]))
        print("Rejected", target, after.strip().splitlines()[0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--rust", action="store_true", help="run the extracted source with stand-in types")
    args = parser.parse_args()
    parts, metadata = algorithms()
    check_binding(parts, metadata)
    with tempfile.TemporaryDirectory() as tmp:
        proofs(Path(tmp))
        if args.rust:
            harness(Path(tmp), parts)
