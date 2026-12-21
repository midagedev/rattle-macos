# SPDX-License-Identifier: Apache-2.0
"""Project complete selected replay records in crate order, with no decoded re-encoding."""
from pathlib import Path
import subprocess

from boundary import Reader
from coverage_pages import numbers

here = Path(__file__).resolve().parent


def selected(work, verdict):
    reader = Reader(verdict)
    reader.take(12)
    items = {}
    for _ in range(reader.count()):
        reader.unit(items)
    streams = {}
    for crate in ("heap", "os", "core"):
        source = (work/(crate+".mir")).read_bytes()
        unit = Reader(source)
        unit.take(58)
        for role in ("functions", "declarations"):
            stream = []
            for _ in range(unit.count()):
                first = unit.pos
                key = unit.take(8)
                unit.take(unit.count())
                unit.take(unit.number(4))
                if key in items:
                    stream.append(source[first:unit.pos])
            streams[f"{crate}-{role}"] = stream
        if unit.count():
            raise ValueError("expected no foreign names")
        unit.take(8)
        unit.finish()
    return streams


def stage(src, work, verdict):
    streams = selected(work, verdict)
    records = []
    for name, stream in streams.items():
        entries = ",\n".join("    "+numbers(item) for item in stream)
        records.append(f"abbrev pub {name} : Records\n{name} = [\n{entries}\n]")
    model = (here/"Replay.antt").read_text().replace("-- REPLAY BYTES", "\n\n".join(records))
    (src/"Replay.antt").write_text(model)
    return streams


def negative(src, cmd, streams):
    """Keep the verified pages immutable; mutate the replay comparison only."""
    path = src/"Replay.antt"
    original = path.read_text()
    bad = {}

    def claim(label, group, proposal):
        theorem = f"bad-replay-{label}"
        bad[theorem] = f"""pub {theorem} : equal-records (from-groups {group}) ({proposal}) ≡ true
{theorem} = refl"""

    for group, name in [("fn10", "heap-functions"), ("decl10", "heap-declarations"),
                        ("fn14", "os-functions"), ("decl14", "os-declarations"),
                        ("fn15", "core-functions"), ("decl15", "core-declarations")]:
        head = streams[name][0]
        for field, i in [("id", 0), ("name", 9), ("body", len(head)-1)]:
            altered = bytearray(head)
            altered[i] ^= 1
            claim(f"{name}-{field}", group, f"{numbers(altered)} ∷ drop 1 {name}")
    claim("omitted", "fn10", "drop 1 heap-functions")
    claim("duplicated", "fn15", "core-functions ++ core-functions")
    claim("wrong-role", "decl14", "os-functions")
    claim("reordered", "decl15", "drop 1 core-declarations ++ take 1 core-declarations")
    path.write_text("from native.List use drop, take\n" + original + "\n\n" + "\n\n".join(bad.values()) + "\n")
    trial = subprocess.run(cmd + [path], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=180)
    missing = [key for key in bad if f"in `{key}`" not in trial.stdout]
    if trial.returncode != 1 or missing:
        raise ValueError((missing, trial.stdout[:500]))
    path.write_text(original)
    print(f"Rejected {len(bad)} replay mutations", flush=True)
