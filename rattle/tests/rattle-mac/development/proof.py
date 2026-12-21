# SPDX-License-Identifier: Apache-2.0
"""Check the proof driver's refusal paths using a tiny crate without std."""
import os
from pathlib import Path
import signal
import subprocess as sp
import tempfile

from check import BIN, ROOT, APP, LIB, FIX, interrupt, stop

os.nice(10)
signal.signal(signal.SIGTERM, interrupt)
proof = (FIX / "mylib/proofs/Lib.antt").read_text()
with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    source = work / "lib.rt"
    answers = work / "Lib.antt"
    command = ["/opt/homebrew/bin/bash", ROOT / "tools/prove/rattle-prove",
               "--rattle", BIN, "--source", os.environ.get("RATTLE_PROVE_SOURCE", ROOT),
               "--threads", "1", "--work", work / "proof", "--target", "aarch64-macos",
               "--prove-only", "--proof", f"mylib/Lib.antt={answers}", f"mylib={source}"]
    caller = work / "app.rt"
    caller_proof = FIX / "app/proofs/Lib.antt"
    command.extend(["--proof", f"app/Lib.antt={caller_proof}", f"app={caller},mylib"])
    stricter = LIB.replace("n < 42", "n < 41")
    for name, code, terms, diagnostic, app in [
        ("valid", LIB, proof, "", APP),
        ("caller rejected", stricter, proof, "goal does not follow", APP),
        ("caller repaired", stricter, proof, "", APP.replace("41", "40")),
        ("false ensures", LIB.replace("result ≤ 42", "result < 5"), proof, "goal does not follow", APP),
        ("invalid proof", LIB, proof.replace("grind_qf", "missing_evidence"), "missing_evidence", APP),
        ("restored", LIB, proof, "", APP),
    ]:
        caller.write_text(app)
        source.write_text(code)
        answers.write_text(terms)
        with sp.Popen(command, start_new_session=True, stdout=sp.PIPE, stderr=sp.STDOUT,
                      text=True, stdin=sp.DEVNULL) as p:
            try:
                output = p.communicate(timeout=600)[0]
            finally:
                stop(p)
        if p.returncode != int(bool(diagnostic)) or diagnostic not in output:
            raise RuntimeError(f"{name}: {output[-2000:]}")
        rejected = "app" if name == "caller rejected" else "mylib"
        if diagnostic and (f"the theorem step of {rejected} failed" not in output
                           or (work / f"proof/{rejected}.done").exists()):
            raise RuntimeError(f"unexpected proof state: {output[-2000:]}")
        if not diagnostic and not all((work / f"proof/{crate}.done").is_file()
                                      for crate in ("mylib", "app")):
            raise RuntimeError(f"{name}: missing proof marker")
        print(f"{name} passed", flush=True)
