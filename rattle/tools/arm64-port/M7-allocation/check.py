# SPDX-License-Identifier: Apache-2.0
"""Check the successful baseline trace's scalar allocation phases."""
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "M7-writes"))
from measure import section

# Each None denotes an instruction whose allocation fields AnTT checks.
prefix = [0xa9bf7bfd, 0x910003fd, None, 0xeb1b00df, 0x5400004a]
suffix = [0x910003bf, 0xa8c17bfd, 0xd65f03c0]
templates = {
    "mylib::next.thunk": (prefix + [0x1400005f, 0x910000df, 0xaa0003e6, 0xd3401cc6,
                                    None, None, 0xb10004c6, None, None] + suffix, [9, 12]),
    "app::main.thunk": (prefix + [0x14000047, 0x910000df, 0xd2800520, 0x97ffffe0,
                                  0xd3401cc6, None, None] + suffix, [10]),
}


def extract(path):
    syms = subprocess.check_output(["nm", path], text=True)
    layout = subprocess.check_output(["otool", "-l", path], text=True)
    base = int(re.search(r"sectname __text\s+segname __TEXT\s+addr (0x\w+)", layout)[1], 16)
    code = section(path.read_bytes())
    phases = []
    for name, (template, starts) in templates.items():
        address, = re.findall(r"^([0-9a-f]+) [tT] " + re.escape(name) + "$", syms, re.M)
        offset = int(address, 16) - base
        if offset < 0 or offset % 4:
            raise ValueError(name)
        words = struct.unpack_from(f"<{len(template)}I", code, offset)
        if any(t is not None and w != t for t, w in zip(template, words)):
            raise ValueError(f"review surrounding code for {name}")
        for i in starts:
            phases.append((words[2], words[i], words[i+1]))
    return phases


phases = [(0xd10183a6, 0xf81e83a6, 0xf85e83a6),
          (0xd10183a6, 0xf81e03a6, 0xf85e03a6),
          (0xd10143a6, 0xf81e83a6, 0xf85e83a6)]
if sys.argv[1:]:
    actual = [extract(Path(arg)) for arg in sys.argv[1:]]
    if any(plan != actual[0] for plan in actual):
        raise ValueError("allocation changed across artifacts")
    phases = actual[0]

os.chdir(here)
antt = Path(os.getenv("ANTT", "../../../build/cargo-mac/release/antt")).resolve()
cmd = [antt, "check", "-j", "1", "--no-cache", "src"]
project = json.loads(Path("antt-project.json").read_text())
project["mounts"] = {k: str(Path(v).resolve()) for k, v in project["mounts"].items()}
body = Path("src/Lib.antt").read_text().replace("use ◌≡◌", "use refl, ◌≡◌")
for i, (sub, st, ld) in enumerate(phases):
    body += f"""
pub phase-{i} : (validate {sub} {st} {ld} ≡ true) × (registers {st} 2 ≡ 6)
phase-{i} = (refl, refl)
"""
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root / "antt-project.json").write_text(json.dumps(project))
    (root / "src").mkdir()
    file = root / "src/Lib.antt"
    file.write_text(body)
    subprocess.run(cmd, cwd=root, check=True)
    sub, st, ld = phases[0]
    for label, words in [
        ("misaligned frame", (sub ^ (8 << 10), st, ld)),
        ("alias frame pointer", (sub, 0xf80003a6, 0xf84003a6)),
        ("past frame", (sub, 0xf81003a6, 0xf85003a6)),
        ("different reload", (sub, st, ld ^ (8 << 12))),
        ("wrong register", (sub, st ^ 1, ld ^ 1)),
    ]:
        a, b, c = words
        file.write_text(body.replace(f"validate {sub} {st} {ld}", f"validate {a} {b} {c}", 1)
                        .replace(f"registers {st} 2", f"registers {b} 2", 1))
        run = subprocess.run(cmd, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if run.returncode != 1 or "in `phase-0`" not in run.stdout:
            raise ValueError(f"{label}: {run.stdout[:500]}")
        print("Rejected", label)
print(f"Validated {len(phases)} phases from {len(sys.argv)-1} native files")
