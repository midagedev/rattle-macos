# SPDX-License-Identifier: Apache-2.0
"""Propose record lengths; AnTT checks their continuity and payloads against fixed pages."""
from pathlib import Path
import subprocess
import re

here = Path(__file__).resolve().parent


def numbers(ns):
    return "[ " + ", ".join(map(str, ns)) + " ]"


def propose(reader):
    reader.take(13)
    for _ in range(9):
        reader.unit({})
    parts = []
    for unit in (10, 14, 15):
        if unit == 14:
            for _ in range(3):
                reader.unit({})
        for kind in ("fn", "decl"):
            start = reader.pos
            count = reader.count()
            if reader.pos != start + 1:
                raise ValueError("expected a one-byte list count")
            groups = []
            for i in range(count):
                at = reader.pos
                reader.take(8)
                reader.take(reader.count())
                reader.take(reader.number(4))
                if i % 8 == 0:
                    groups.append((at, []))
                groups[-1][1].append(reader.pos - at)
            parts.append((f"{kind}{unit}", start, count, reader.pos, groups))
    return parts


def pages_source(data):
    blocks = [data[i:i+1024] for i in range(0, len(data), 1024)]
    return """from Prim.Native.Nat use ℕ
from std.List use List, [], ◌∷◌
abbrev pub pages : List (List ℕ)
pages = [\n""" + ",\n".join("    "+numbers(block) for block in blocks) + "\n]\n"


def stage(src, reader):
    (src/"Pages.antt").write_text(pages_source(reader.data))
    parts = propose(reader)
    wire = (here/"Wire.antt").read_text()
    wire = wire[wire.index("abbrev pub WireItem"):wire.index("abbrev pub wire-unit")]
    packed = (here/"Packed.antt").read_text()
    packed = packed[packed.index("abbrev pub statements-of"):packed.index("-- Only the concrete")]
    aux = (here/"Companions.antt").read_text()
    aux = aux[aux.index("abbrev pub declaration-ok"):aux.index("abbrev pub checked-lease")]
    code = (here/"Coverage.antt").read_text().replace("-- SHARED DECODERS", wire+packed+aux)
    upstream = here.parents[2]/"compiler/mir/specs/Internal"
    unfolding = "unfolding ◌>>=◌ return fail compact little_endian raw_bytes list_of repeat short_byte_string byte_string text\n"
    for mod in ("Parser", "Shape", "Shapes", "Sound"):
        names = re.findall(r"^\s*unfoldable pub (\S+) :", (upstream/(mod+".antt")).read_text(), re.M)
        unfolding += "    " + " ".join(mod+"."+n for n in names) + "\n"
    proposals = []
    for name, start, _, _, groups in parts:
        entries = ", ".join(f"({at}, {numbers(sizes)})" for at, sizes in groups)
        proposals.append(f"abbrev pub {name} : List Group\n{name} = [ {entries} ]")
        if name not in ("fn10", "fn14"):
            proposals.append(f"abbrev pub start-{name} : ℕ\nstart-{name} = {start}")
    proposals += [f"abbrev pub start-lease : ℕ\nstart-lease = {parts[1][3]}",
                  f"abbrev pub end-records : ℕ\nend-records = {reader.pos}"]
    code = code.replace("-- GROUPS", "\n\n".join(proposals))
    code += f"""
pub reviewed : audit 988 (page 0) (slice start-lease 79) ≡ true
{unfolding}reviewed = refl
"""
    (src/"Coverage.antt").write_text(code)
    return parts


def negative(src, cmd, data, parts):
    path = src/"Coverage.antt"
    pages = src/"Pages.antt"
    original = path.read_text()
    tests = []

    def alter(label, old, new):
        if original.count(old) != 1 or old == new:
            raise ValueError(label)
        tests.append((label, original.replace(old, new), data))

    # Move an entire group by one byte. Separately move an internal
    # boundary, preserving both the group start and its total size.
    groups = parts[0][-1]
    second = groups[1][0]
    for delta in (-1, 1):
        alter(f"group boundary {delta:+}", f"({second}, [", f"({second+delta}, [")
    sizes = groups[0][1]
    alter("overlapping payload", numbers(sizes), numbers([sizes[0]+1, sizes[1]-1, *sizes[2:]]))
    alter("short lease", "audit 988 (page 0) (slice start-lease 79)",
          "audit 988 (page 0) (slice start-lease 78)")
    alter("early prefix", "audit 988 (page 0)", "audit 987 (page 0)")
    for name, start, _, _, chunks in parts:
        # Do not regenerate offsets for these corruptions. Damage exactly
        # one byte inside a payload, keeping the item's outer length intact.
        at, sizes = chunks[-1]
        record = at + sum(sizes[:-1])
        n = data[record+8]
        if n == 255:
            raise ValueError("review long fixture name")
        body = record + 9 + n + 4
        tests.append((name + " payload", original, data[:body] + bytes([255]) + data[body+1:]))
    for label, i in [("wrong count", parts[0][1]), ("bad UTF-8", groups[0][0] + 9),
                     ("damaged optimizer hints", len(data)-34)]:
        tests.append((label, original, data[:i] + bytes([255]) + data[i+1:]))
    tests.append(("truncated checksum", original, data[:-1]))
    tests.append(("extra verdict byte", original, data + bytes([0])))
    for label, text, damaged in tests:
        if text == original and damaged == data:
            raise ValueError(label)
        path.write_text(text)
        pages.write_text(pages_source(damaged))
        trial = subprocess.run(cmd + [path], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               timeout=180)
        if trial.returncode != 1 or "in `reviewed`" not in trial.stdout:
            raise ValueError((label, trial.stdout[:500]))
    path.write_text(original)
    pages.write_text(pages_source(data))
    print(f"Rejected {len(tests)} full-verdict coverage mutations", flush=True)
