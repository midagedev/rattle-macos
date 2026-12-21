#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run with python3 -B report.py /path/to/rattle-aarch64-macos."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile


BEGIN = "native-object selection attempt begins (may be retried)"
PREFIX = "note: experimental ARM64 O3 object: "
SUMMARY = re.compile(re.escape(PREFIX) + r"(\d+) selected, (\d+) locally rewritten, "
                     r"(\d+) baseline, (\d+) total function bodies")
TRUST = "note: this code is specialized, so no theorem covers it"
HELPER = """#[inline(never)]
pub fn scale(x: u64) -> u64 { x * 16 }
#[inline(never)]
pub fn quotient(x: u64, y: u64) -> u64 { x / y }
#[inline(never)]
pub fn plain(x: u64) -> u64 { x / 7 }
#[inline(never)]
pub fn noop() {}
"""


def verify(log, expected=None, trace=True):
    lines = log.splitlines()
    summaries = [line for line in lines if line.startswith(PREFIX)]
    if len(summaries) != 1 or lines.count(TRUST) != 1:
        raise ValueError(f"missing or duplicate final report or trust note: {log}")
    match = SUMMARY.fullmatch(summaries[0])
    if not match:
        raise ValueError(log)
    counts = tuple(map(int, match.groups()))
    if sum(counts[:3]) != counts[3] or (expected is not None and counts != expected):
        raise ValueError(f"incorrect final report: {log}")
    if not trace:
        if BEGIN in log or "native-arm64 " in log or "native-local " in log:
            raise ValueError(log)
        return counts
    # Some retry attempts may have already produced a complete trace.
    _, marker, final = log.rpartition(BEGIN)
    if not marker or summaries[0] not in final:
        raise ValueError(log)
    rows = re.findall(r"^native-arm64 (\S+) (.+)$", final, re.M)
    # These fixtures have unique function names. Count a body once even
    # when both argument packing and forwarding changed that function.
    bodies = {name: reason for reason, name in rows if reason not in ("data", "missing")}
    selected = {name for name, reason in bodies.items() if reason == "selected"}
    changed = set(re.findall(r"^native-local (?:pair|(?:forward|indexed) \d+) (.+)$", final, re.M))
    if not changed <= bodies.keys() or selected & changed:
        raise ValueError(log)
    actual = (len(selected), len(changed), len(bodies.keys()-selected-changed), len(bodies))
    if actual != counts:
        raise ValueError(f"final trace {actual} differs from report: {log}")
    return counts


def run(compiler, work):
    def step(action, name, out, *args, trace=False):
        command = [compiler, action, "--target", "aarch64-macos", "--threads", "1",
                   "--crate-name", name, "--output", out, *args]
        p = subprocess.run(command, cwd=work, stdin=subprocess.DEVNULL, capture_output=True,
                           timeout=60, text=True, env={**os.environ, "RATTLE_NATIVE_TRACE": str(int(trace))})
        if p.returncode or not (work/out).stat().st_size:
            raise ValueError((command, p.returncode, p.stderr))
        return p.stderr

    for name, source in [("helper", HELPER), ("idle", "pub fn noop() {}\n")]:
        (work/f"{name}.rt").write_text(source)
        step("bodies", name, name+".rtb", name+".rt")
    log = step("object", "helper", "mixed.rto", "-O3", "--notes", "helper.rtb", trace=True)
    counts = verify(log, (1, 2, 1, 4))
    verify(BEGIN+"\nnative-arm64 selected prior::discarded\n"+log, counts)
    for bad in (log+log, log.replace(TRUST, ""), log.replace("1 selected", "2 selected"),
                log.replace("native-arm64 selected", "native-arm64 frame")):
        try:
            verify(bad)
        except ValueError:
            continue
        raise ValueError("accepted a corrupt report")
    verify(step("object", "helper", "quiet.rto", "-O3", "--notes", "helper.rtb"),
           counts, trace=False)
    verify(step("object", "idle", "idle.rto", "-O3", "--notes", "idle.rtb", trace=True),
           (0, 0, 1, 1))
    silent = step("object", "helper", "library.rto", "-O3", "--library-crates", "helper", "helper.rtb")
    forced = step("object", "helper", "forced.rto", "-O3", "--library-crates", "helper",
                  "--notes", "helper.rtb", trace=True)
    verify(forced, counts)
    normal = step("object", "helper", "default.rto", "helper.rtb", "--notes", trace=True)
    for output in (silent, normal):
        if PREFIX in output or BEGIN in output:
            raise ValueError(output)
    if len({(work/n).read_bytes() for n in ("mixed.rto", "quiet.rto", "library.rto", "forced.rto")}) != 1:
        raise ValueError("reporting changed the object bytes")
    print("Mixed and baseline-only coverage, note suppression, unchanged object bytes and four mutations passed")
    (work/"app.rt").write_text(HELPER + """
fn main() -> u8 {
    noop();
    if quotient(scale(21), 8) == 42 { 42 } else { 1 }
}
""")
    step("bodies", "app", "app.rtb", "app.rt")
    merged = step("object", "app", "app.rto", "-O3", "--whole-program", "--notes", "app.rtb", trace=True)
    merged_counts = verify(merged)
    if not merged_counts[0] or "native-arm64 selected app::scale" not in merged:
        raise ValueError(f"missing merged scale selection: {merged}")
    print("Merged object trace and report agree", merged_counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    with tempfile.TemporaryDirectory() as tmp:
        run(parser.parse_args().compiler.resolve(), Path(tmp))
