# SPDX-License-Identifier: Apache-2.0
"""Merge native results against the complete upstream inventory, including partial runs."""
import argparse
from collections import Counter
import csv
from pathlib import Path
import sys

COLUMNS = ["suite", "label", "rule", "line", "status", "detail"]
STATUSES = ("pass", "fail", "skip", "unrun")


def read(filename):
    with filename.open(newline="") as stream:
        rows = csv.reader(stream, delimiter="\t")
        if next(rows, None) != COLUMNS:
            sys.exit(f"{filename}: unexpected header")
        seen = set()
        for row in rows:
            if len(row) != len(COLUMNS) or row[4] not in STATUSES:
                sys.exit(f"{filename}: malformed row {row}")
            key = tuple(row[:4])
            if key in seen:
                sys.exit(f"{filename}: duplicate declaration {key}")
            seen.add(key)
            yield key, row[4:]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path, help="complete --inventory output folder")
    parser.add_argument("results", nargs="+", type=Path, help="run folders in chronological order")
    parser.add_argument("--write", type=Path, help="write the merged non-unrun rows as TSV")
    args = parser.parse_args()
    cases = dict(read(args.inventory / "cases.tsv"))
    if len(cases) != 888 or any(value[0] not in ("unrun", "skip") for value in cases.values()):
        sys.exit("expected the pinned upstream inventory")
    for folder in args.results:
        for key, value in read(folder / "cases.tsv"):
            if key not in cases:
                sys.exit(f"{folder}: unknown declaration {key}")
            if value[0] in ("unrun", "skip"):
                continue
            if cases[key][0] == "skip":
                sys.exit(f"{folder}: unexpected execution of excluded case {key}")
            if cases[key][0] in ("pass", "fail"):
                print(f"{key[1]}: {cases[key]} replaced by {value}", file=sys.stderr)
            cases[key] = value
    counts = {p.name: Counter() for p in (args.inventory / "tests").iterdir() if p.is_dir()}
    for key, value in cases.items():
        counts[key[0]][value[0]] += 1
    if args.write:
        with args.write.open("w", newline="") as stream:
            writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
            writer.writerow(COLUMNS)
            for key, value in cases.items():
                if value[0] != "unrun":
                    writer.writerow([*key, *value])
    print("| Suite | Pass | Fail | Skip | Unrun |")
    print("| --- | ---: | ---: | ---: | ---: |")
    for suite, count in [*sorted(counts.items()), ("**Total**", sum(counts.values(), Counter()))]:
        print("|", suite, "|", " | ".join(str(count[s]) for s in STATUSES), "|")


if __name__ == "__main__":
    main()
