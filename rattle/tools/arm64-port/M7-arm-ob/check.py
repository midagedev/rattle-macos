# SPDX-License-Identifier: Apache-2.0
"""Type-check the Arm ordered-before fragment and reject broken derivations."""
import json
import os
from pathlib import Path
import subprocess
import tempfile


def main():
    here = Path(__file__).resolve().parent
    source = (here / "src/Lib.antt").read_text()
    config = json.loads((here / "antt-project.json").read_text())
    config["mounts"] = {k: str((here / v).resolve()) for k, v in config["mounts"].items()}
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "src").mkdir()
        (root / "antt-project.json").write_text(json.dumps(config))

        def check(model, failure=None):
            (root / "src/Lib.antt").write_text(model)
            run = subprocess.run([os.environ["ANTT"], "check", "-j", "1", "--no-cache", "src"],
                                 cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if failure is None:
                if run.returncode or "0 rejected, 0 with holes" not in run.stdout:
                    raise RuntimeError(run.stdout)
                print(run.stdout.splitlines()[0], flush=True)
            elif run.returncode != 1 or f"in `{failure}`" not in run.stdout:
                raise RuntimeError(f"expected rejection in {failure}: {run.stdout[:800]}")
            else:
                print("Rejected", failure, flush=True)

        check(source)
        for before, after, target in [
            ("g.source r ≡ w", "g.source r ≡ r", "forbidden_mp"),
            ("g.version a < g.version b", "g.version b < g.version a", "fresh"),
            ("rfe : {w r : ℕ} → Rf g w r → Ext g w r → Ob g w r",
             "rfe : {w r : ℕ} → Rf g w r → Ext g w r → Ob g r w", "relay"),
            ("Pair g r w → Ob g r w", "Pair g r w → Ob g w r", "relay"),
            ("Po g x w → L g w → Ob g x w", "Po g x w → L g w → Ob g w x", "ordered"),
            ("A g r → Po g r y → Ob g r y", "A g r → Po g r y → Ob g y r", "ordered"),
            ("g.version (g.source r) + 1\nadjacent", "g.version (g.source r) + 2\nadjacent", "adjacent"),
            ("Co g x w → NoInternal g r w → ⊥", "Co g x w → NoInternal g r w → Unit", "adjacent"),
            ("messages 0xF9000006 observe", "messages publish observe", "weak_order"),
            ("messages publish 0xF9400006", "messages publish observe", "weak_read_order"),
            ("valid_mp : Increasing (mp 1)", "valid_mp : Increasing (mp 0)", "valid_mp"),
            ("g.location q) ≤ g.version (g.source q)\ntransferred",
             "g.location q) ≡ g.version (g.source q)\ntransferred", "transferred"),
        ]:
            if source.count(before) != 1:
                raise ValueError(before)
            check(source.replace(before, after), target)


if __name__ == "__main__":
    main()
