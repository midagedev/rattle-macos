#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exercise link reproduction on a retained proved executable, without running the modified image."""
import argparse
from contextlib import contextmanager
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "M7-symbols"))
sys.path.insert(0, str(HERE.parent / "M7-replay"))
from retained import objects
from symbols import symbols
from relink import reproduce, parameters


@contextmanager
def rejected(message):
    try:
        yield
    except ValueError as exc:
        if message not in str(exc):
            raise
        print("Rejected", exc)
    else:
        raise AssertionError(f"expected a refusal containing {message}")


def check(work, exe, proof, compiler):
    baseline = reproduce(work, proof, compiler, exe, [])
    print(f"Reproduced {exe.name} from {len(baseline['inputs']['objects'])} Rattle objects")
    for flags in (["--table-space"], ["--output", "11"], ["--stack-size", "-4"],
                  ["--stack-size", "16M"], ["--table-space", str(2**64)]):
        with rejected("validation linker option"):
            parameters(flags)
    # Change one instruction in an external helper, outside the selected leaf.
    # A new ad-hoc signature alone cannot establish that this is the driver's image.
    image = bytearray(exe.read_bytes())
    pc, _ = symbols(image)["_rattle_darwin_start"]
    segment = 32 + struct.unpack_from("<I", image, 36)[0]
    vm, _, file, size = struct.unpack_from("<4Q", image, segment + 24)
    if not vm <= pc <= vm + size - 4:
        raise ValueError("Darwin helper outside __TEXT")
    image[file + pc - vm] ^= 1
    folder = work / "changed"
    folder.mkdir()
    changed = folder / exe.name
    changed.write_bytes(image)
    subprocess.run(["codesign", "--force", "--sign", "-", changed], check=True)
    subprocess.run(["codesign", "--verify", changed], check=True)
    with rejected("relinked image differs"):
        reproduce(work, proof, compiler, changed, [])
    # Use private copies of the runtime files. Never write to the proof cache.
    _, cached = objects(proof)
    runtime = work / "runtime"
    runtime.mkdir()
    rows = (proof / "objects.tsv").read_text().splitlines()
    (work / "objects.tsv").write_text("\n".join(rows[:-1] + [f"runtime\t{runtime}"]) + "\n")
    for bad in ("shim", "threads"):
        for name in ("shim.o", "threads.o"):
            shutil.copyfile(cached / name, runtime / name)
        (runtime / f"{bad}.o").write_bytes(b"different object")
        with rejected(f"cached {bad}.o differs"):
            reproduce(work, work, compiler, exe, [])
    if reproduce(work, proof, compiler, exe, []) != baseline:
        raise ValueError("linker inputs or output changed across repetitions")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--proof-dir", type=Path)
    args = parser.parse_args()
    exe = args.executable.resolve(strict=True)
    proof = args.proof_dir or exe.with_name(exe.name + ".build") / "prove"
    with TemporaryDirectory() as scratch:
        check(Path(scratch), exe, proof, args.compiler.resolve(strict=True))
