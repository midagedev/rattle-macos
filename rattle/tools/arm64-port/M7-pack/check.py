# SPDX-License-Identifier: Apache-2.0
"""Check byte provenance and optionally bind the result to M6 packing.o words."""
import json
import replay
import runpy
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def emitted(obj, candidate_obj=None):
    guards = runpy.run_path(str(HERE.parent / "M6-pack-guards/check.py"))
    native = guards["read"](obj)
    previous = guards["read"](candidate_obj) if candidate_obj else {}
    proofs = []
    for name, entry in native.items():
        frame = guards["guarded"](entry)
        words = entry[1][7:-3]
        guards["optimized"](name, words)
        size = int(name[-2:]) // 8
        reverse = "_be" in name
        op = f"(some {words[0]})" if len(words) == 3 else "none"
        transfer = words[-1]
        if candidate_obj:
            if guards["guarded"](previous[name]) != frame:
                raise ValueError(f"changed frame guard for {name}")
            body = previous[name][1][7:-3]
            guards["candidate"](name, body, frame)
            proofs.append(replay.witness(name, replay.lanes(body, frame), size, reverse, op, transfer))
        tags = bytes(1 << i for i in range(size))
        tag = int.from_bytes(tags, "big" if reverse else "little")
        premise = f"Low input {tag} out" if size == 4 else f"Valid input (byte {tag}) out"
        lemma = ("rev" if reverse else "move") + ("-w" if size == 4 else "-x")
        label = name.replace("_", "-")
        proofs.append(f"""
pub {label} : (input out : ℕ → ℕ) → {premise} →
    (i : ℕ) → i < {size} → execute {op} {transfer} input i ≡ some (out i)
{label} = {lemma}
""")
        if name.startswith("unpack"):
            proofs.append(f"""
pub {label}-high : (input out : ℕ → ℕ) → Valid input (byte {tag}) out →
    (i : ℕ) → 4 ≤ i → execute {op} {transfer} input i ≡ some (out i)
{label}-high = {lemma[:-1]}high
""")
    return "".join(proofs)


def main():
    if len(sys.argv) > 3:
        raise SystemExit("usage: check.py [native.o [candidate.o]]")
    model = (HERE / "src/Lib.antt").read_text()
    extra = emitted(*map(Path, sys.argv[1:])) if len(sys.argv) >= 2 else ""
    config = json.loads((HERE / "antt-project.json").read_text())
    config["mounts"] = {k: str((HERE / v).resolve()) for k, v in config["mounts"].items()}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "src").mkdir()
        (root / "antt-project.json").write_text(json.dumps(config))

        def check(source, expected=()):
            (root / "src/Lib.antt").write_text(source)
            run = subprocess.run([os.environ["ANTT"], "check", "-j", "1", "--no-cache", "--no-advice", "src/Lib.antt"],
                                 cwd=root, capture_output=True, text=True, timeout=900)
            log = run.stdout + run.stderr
            if not expected:
                if run.returncode or "0 with holes" not in log:
                    raise ValueError(log[:1100])
                print(log, flush=True)
            else:
                missing = [name for name in expected if f"in `{name}`" not in log]
                if run.returncode != 1 or missing:
                    raise ValueError((missing, log[-1100:]))
                print("Rejected", *expected, flush=True)

        check(model + extra)
        mutants = {}

        def mutate(name, wrong):
            # Keep original dependencies intact. Every bad declaration must
            # fail in its own right, even when checked together.
            label = "bad-" + name
            mutants[label] = wrong.replace("pub " + name + " :", "pub " + label + " :").replace(
                "\n" + name + " ", "\n" + label + " ")

        for name, old, new in [
            ("unknown", "Sound input 255 v", "Sound input 1 v"),
            ("join", "(bit_or a b) (bit_or x y)", "a (bit_or x y)"),
            ("shifted-left", "(move k v)", "(move (k + 1) v)"),
            ("shifted-right", "(cut k n v)", "(cut 0 n v)"),
            ("stored", "(put p n x y)", "(put (p + 1) n x y)"),
            ("loaded", "(cut p (p + n) v)", "(cut p (p + n + 1) v)"),
            ("same-4", "0x08040201", "0x08020201"),
            ("reverse-8", "(7 - i)", "(6 - i)"),
            ("rev-w", "0x5AC00800", "0x2A0003E0"),
            ("move-x", "0xAA0003E6", "0xAA0103E6"),
            ("move-high", "4 ≤ i", "3 ≤ i"),
        ]:
            start = model.index("pub " + name + " :")
            stmt = model[start:].split("\n\n", 1)[0]
            if stmt.count(old) != 1:
                raise ValueError(old)
            mutate(name, stmt.replace(old, new))
        if len(sys.argv) == 3:
            label = "pack-be32-lane-0"
            stmt = extra[extra.index("pub " + label + " :"):].split("\n\n", 1)[0]
            wrong = stmt.replace("(input 3)", "(input 2)", 1)
            mutate(label, wrong)
        if extra:
            for label in ("pack-le32", "pack-be64", "unpack-be32-high"):
                start = extra.index("pub " + label + " :")
                stmt = extra[start:].split("\n\n", 1)[0]
                wrong = stmt.replace(str(0xAA0003E6), str(0xAA0103E6))
                mutate(label, wrong)
        check(model + "\n\n" + "\n\n".join(mutants.values()) + "\n", mutants)


if __name__ == "__main__":
    main()
