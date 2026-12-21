# SPDX-License-Identifier: Apache-2.0
"""Review gate for the native ARM64 encoder surface, not a proof counter."""
import argparse
from collections import Counter
import hashlib
from pathlib import Path
import re

here = Path(__file__).resolve().parent
source = here.parents[2] / "compiler/backend/arm64/encode/src"


def scan(files, manifest):
    found, totals, rows = {}, Counter(), []
    for filename, text in files.items():
        for line, code in enumerate(text.splitlines(), 1):
            # This crate currently has only top-level, single-line function names.
            code = code.partition("//")[0]
            if not re.search(r"\bfn\b", code):
                continue
            match = re.match(r"^(pub )?fn (\w+)\(", code)
            if not match or len(re.findall(r"\bfn\b", code)) != 1:
                raise ValueError(f"review syntax at {filename}:{line}")
            key = (filename, match[2])
            if key in found:
                raise ValueError(f"duplicate declaration {key}")
            found[key] = (line, bool(match[1]))
    for row in manifest.splitlines():
        if not row or row.startswith("#"):
            continue
        module, kind, family, names, related = (part.strip() for part in row.split("|"))
        if kind not in ("word", "helper") or not family or not names:
            raise ValueError(f"bad classification {row}")
        filename = module + ".rt"
        links = []
        for name in names.split():
            key = (filename, name)
            if key not in found:
                raise ValueError(f"unknown or repeated entry {key}")
            line, public = found.pop(key)
            if kind == "word" and not public:
                raise ValueError(f"nonpublic word entry {key}")
            totals[kind if public else "private"] += 1
            links.append(f"[`{name}`](../../../compiler/backend/arm64/encode/src/{filename}#L{line})")
        refs = []
        for ref in related.split():
            if not re.fullmatch(r"[a-z0-9-]+", ref) or not (here.parent / f"M7-{ref}/README.md").is_file():
                raise ValueError(f"missing related evidence {ref}")
            refs.append(f"[{ref}](../M7-{ref}/README.md)")
        rows.append(f"| {module} | {kind} | {family} | {', '.join(links)} | {', '.join(refs) or '—'} |")
    if found:
        raise ValueError(f"unclassified declarations {sorted(found)}")
    return totals, rows


def render(files, manifest):
    totals, rows = scan(files, manifest)
    stamps = [f"- `{name}` · `{hashlib.sha256(text.encode()).hexdigest()}`"
              for name, text in sorted(files.items())]
    return "\n".join([
        "# Native ARM64 encoding inventory", "",
        f"{sum(totals.values())} functions in {len(files)} files across {len(rows)} review groups.",
        f"{totals['word']} public word encoders, {totals['helper']} public helpers and {totals['private']} private helpers.",
        "Links identify related work only. See [scope and limitations](README.md).", "",
        "| Module | Kind | Group | Declarations | Related evidence |",
        "| --- | --- | --- | --- | --- |", *rows, "",
        "## Reviewed source digests", "", *stamps, "",
    ])


def check():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="regenerate after reviewing the encoder changes")
    args = parser.parse_args()
    files = {p.relative_to(source).as_posix(): p.read_text() for p in source.rglob("*.rt")}
    manifest = (here / "families.txt").read_text()
    report = render(files, manifest)
    for changed, table, reason in [
        ({**files, "new.rt": "pub fn extra() -> u32 { 0 }"}, manifest, "unclassified"),
        ({**files, "new.rt": "pub const fn extra() -> u32 { 0 }"}, manifest, "review syntax"),
        (files, manifest + "\nbranch | word | Duplicate | branch |", "unknown or repeated"),
        (files, manifest.replace("| steps addends", "| missing-evidence"), "missing related"),
    ]:
        try:
            render(changed, table)
        except ValueError as error:
            if reason not in str(error):
                raise
        else:
            raise ValueError(f"missed {reason}")
    changed = {**files, "branch.rt": files["branch.rt"].replace("0x1400", "0x1500", 1)}
    if render(changed, manifest) == report:
        raise ValueError("missed changed encoding constant")
    path = here / "INVENTORY.md"
    if args.refresh:
        path.write_text(report)
    elif path.read_text() != report:
        raise SystemExit("Stale ARM64 inventory. Review encoder changes before running --refresh.")
    print(*report.splitlines()[2:4], "Rejected five inventory mutations.", sep="\n")


if __name__ == "__main__":
    check()
