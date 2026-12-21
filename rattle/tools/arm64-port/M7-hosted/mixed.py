#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check Darwin u32/u64/u32/u32 stack transfers in both directions."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from check import HERE, check, fill, image, transitive

FIX = HERE / "mixed"
DARWIN = (0, 8, 16, 20)
RATTLE = (16, 24, 32, 40)


def transfer(name, source, target, raw):
    template = (FIX/"Transfer.antt.in").read_text()
    run = []
    for i, (src, dst) in enumerate(zip(source, target, strict=True)):
        template = template.replace(f"S{i}", str(src)).replace(f"T{i}", str(dst))
        ld, st = f"W{2*i}", f"W{2*i+1}"
        memory = f"m{i}" if i else "m"
        run.append(f"let y{i} = load (width {ld}) {memory} (s + disp {ld}) in")
        run.append(f"let m{i+1} = store (width {st}) {memory} (b + disp {st}) y{i} in")
    return fill(template.replace("DIRECTION", name).replace("RUN", "\n    ".join(run)), raw)


def verify(path):
    names, text = image(path)
    project = json.loads((HERE/"antt-project.json").read_text())
    for key, dep in project["mounts"].items():
        project["mounts"][key] = str((HERE/dep).resolve())
    base = (FIX/"Fields.antt").read_text()
    source = base
    bad = {}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"src").mkdir()
        (root/"antt-project.json").write_text(json.dumps(project))
        for name, start, src, dst in [
            ("toC", names["helper::mixed::adapter"] + 37*4, RATTLE, DARWIN),
            ("toRattle", names["helper::exported::adapter"] + 44*4, DARWIN, RATTLE),
        ]:
            raw = [text[start + 4*i] for i in range(8)]
            source += fill(f"""
pub {name}Fields : Copy W0 W1 4 × Copy W2 W3 8 × Copy W4 W5 4 × Copy W6 W7 4
{name}Fields = (""" + ", ".join(["(refl, refl, refl, refl, refl, refl)"]*4) + ")\n", raw)
            source += transfer(name, src, dst, raw)
            # All instructions between the copies and BL are register loads.
            after = [0xf85700e0 + i*0x8001 for i in range(6)]
            if dst == DARWIN:
                after.extend([0xf94000e6, 0xf94004e7])
            for i, word in enumerate(after):
                if text[start + 32 + 4*i] != word:
                    raise ValueError("unexpected instruction before BL")
            pc = start + 32 + 4*len(after)
            target = names["_mixed" if dst == DARWIN else "helper::exported"]
            sign = int(pc > target)
            source += f"""
pub {name}Call : ({text[pc]} / 33554432 ≡ {74+sign}) ×
    ({pc} + 4 * ({text[pc]} % 67108864) ≡ {target} + {sign} * 268435456)
{name}Call = (refl, refl)
"""
            for label, index, mask in [
                ("wide", 1, 1 << 30), ("short", 2, 1 << 30),
                ("shifted", 3, 1 << 10), ("packed", 7, 1 << 10),
                ("source", 6, 1 << 10),
            ]:
                changed = raw.copy()
                changed[index] ^= mask
                key = f"bad-{name}-{label}"
                bad[key] = transfer(key, src, dst, changed)
            key = f"bad-{name}-base"
            bad[key] = f"pub {key} : Copy {raw[0]^32} {raw[1]} 4\n{key} = (refl, refl, refl, refl, refl, refl)\n"
        check(root, source)
        check(root, base + "\n".join(bad.values()), bad)


def build(compiler, work):
    def run(*args, status=0):
        result = subprocess.run(args, cwd=work, timeout=60, capture_output=True, text=True)
        if result.returncode != status or result.stdout:
            raise ValueError((args, result.returncode, result.stdout, result.stderr))

    objects = []
    for path in (transitive.RUNTIME/"shim.c", transitive.RUNTIME/"threads.c"):
        obj = path.stem + ".o"
        run("cc", "-arch", "arm64", "-O2", "-c", path, "-o", obj)
        objects.extend(["--native-object", obj])
    for name, flags, status in [
        ("mixed", [], 42), ("input", [], 1), ("output", ["-DSWAP_OUTPUT"], 2),
    ]:
        helper = (FIX/"helper.rt").read_text()
        if name == "input":
            helper = helper.replace("0x40200100, 0x098b8ccf", "0x098b8ccf, 0x40200100")
        (work/"helper.rt").write_text(helper)
        run("cc", "-arch", "arm64", "-O2", *flags, "-c", FIX/"bridge.c", "-o", name+".o")
        run(compiler, "build", "--threads", "1", "--target", "aarch64-macos",
            "--crate-name", "app", "--output", name, "--whole-program", "-O3",
            "--unproved", "--executable", "--check-imports", *objects,
            "--native-object", name+".o", "--library-crates", "helper",
            "helper=helper.rt", f"app={FIX/'app.rt'},helper")
        run("codesign", "-v", name)
        run(work/name, status=status)
        print(f"{name}: executable status {status}")
    verify(work/"mixed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--compiler", type=Path)
    group.add_argument("--retained", type=Path, help="linked mixed executable")
    args = parser.parse_args()
    if args.retained:
        verify(args.retained)
    else:
        with tempfile.TemporaryDirectory() as directory:
            build(args.compiler.resolve(), Path(directory))
