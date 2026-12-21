#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the local forwarding theorem and its independent negative controls."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = (HERE / "src/Lib.antt").read_text()


def check(directory, source, rejected=()):
    (directory / "src/Lib.antt").write_text(source)
    run = subprocess.run([os.environ.get("ANTT", "antt"), "check", "-j", "1",
                          "--no-cache", "--no-advice", "src/Lib.antt"],
                         cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True)
    names = set(re.findall(r"in `(bad-[a-zA-Z0-9_-]+)`", run.stdout))
    if (run.returncode != int(bool(rejected)) or names != set(rejected)
            or f"{len(rejected)} rejected, 0 with holes" not in run.stdout):
        raise RuntimeError(run.stdout)
    print(run.stdout.splitlines()[-1].split(";")[0])


def main():
    from frame import check_walk
    check_walk()
    parser = argparse.ArgumentParser()
    parser.add_argument("--assembler", type=Path, help="directory with matched assembler objects")
    args = parser.parse_args()
    # Tripwire for drift between the model and the implementation.
    code = " ".join((HERE.parent / "M6-native/forward.rt").read_text().split())
    for guard in (
        "!crate::pairs::safe_body(old, 20, 28)",
        "let blocked = crate::pairs::blocked(old);",
        "blocked[i] || blocked[i-1] || store & 0xfff07fe0 != 0xf81003a0",
        "512 - ((store >> 12) & 511) > frame",
        "(store ^ 0x00400000) >> 5 != load >> 5",
        "let src = store & 31; let dst = load & 31;",
        "if src >= 18 || dst >= 18 { continue; }",
        "if src == dst { 0xd503201f } else { 0xaa0003e0 | (src << 16) | dst }",
    ):
        if code.count(guard) != 1:
            raise ValueError(f"review forwarding model against compiler: {guard}")
    # Exhaust every imm9 and Rt for STUR with X29 base.
    for imm in range(512):
        for reg in range(32):
            store = 0xf80003a0 | imm << 12 | reg
            if ((store & 0xfff07fe0 == 0xf81003a0)
                    != (store >> 20 == 0xf81 and store >> 5 & 1023 == 29)):
                raise ValueError(store)
            if store ^ 0x400000 != store + 0x400000:
                raise ValueError(store)
    for src in range(18):
        for dst in range(18):
            if 0xaa0003e0 | src << 16 | dst != 0xaa0003e0 + src * 65536 + dst:
                raise ValueError((src, dst))

    mutations = [
        ("stable", "fp (suc i) ≡ fp i", "fp (suc i) ≡ fp i + 1"),
        ("decode", "0xf81", "0xf80"),
        ("decode", "1024 ≡ 29", "1024 ≡ 30"),
        ("decode", "0x400000", "0x400000 + 32768"),
        ("decode", "delta s ≤ frame", "delta s ≤ frame + 8"),
        ("decode", "fp % 16", "fp % 4"),
        ("mov_fields", "≡ 31", "≡ 30"),
        ("forwarded", "replacement src dst", "replacement dst src"),
        ("equivalent", "r (s % 32) < 2 ^ 64", "r (s % 32) ≤ 2 ^ 64"),
        ("equivalent", "optimized m r s l", "optimized m r l s"),
    ]
    bad = {}
    for i, (name, before, after) in enumerate(mutations):
        block = SOURCE[SOURCE.index(f"pub {name} :"):].split("\n\n")[0]
        if block.count(before) != 1:
            raise ValueError(before)
        label = f"bad-{name}-{i}"
        bad[label] = block.replace(before, after).replace(name, label)
    project = json.loads((HERE / "antt-project.json").read_text())
    for key, path in project["mounts"].items():
        project["mounts"][key] = str((HERE / path).resolve())
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "src").mkdir()
        (root / "antt-project.json").write_text(json.dumps(project))
        check(root, SOURCE)
        if args.assembler:
            from sites import sites
            certs = list(sites(args.assembler))
            check(root, SOURCE + "\n" + "\n".join(certs))
            # Hold the old pair fixed and flip the linked word in both
            # the theorem statement and its attempted certificate.
            label, *_, emitted = certs[0].splitlines()[0].split()[1:]
            bad["bad-linked"] = certs[0].replace(label, "bad-linked").replace(
                emitted, str(int(emitted) ^ 1))
        check(root, SOURCE + "\n" + "\n\n".join(bad.values()), bad)


if __name__ == "__main__":
    main()
