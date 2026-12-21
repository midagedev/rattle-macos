# SPDX-License-Identifier: Apache-2.0
"""Replay the baseline trace or compare a supplied native artifact set."""
import argparse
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
from boundary import verify

parser = argparse.ArgumentParser()
parser.add_argument("--artifacts", nargs=4, type=Path, metavar=("MIR", "VERDICT", "OBJECT", "EXE"))
args = parser.parse_args()
model = (here / "Lib.antt").read_text()
words = re.findall(r"some (0x[0-9A-F]{8})", model.split("pub sequence :")[1])
if len(words) != 7 or words[4] != "0xB10004C6":
    raise ValueError("review instruction sequence")
expected = struct.pack("<7I", *(int(w, 16) for w in words))


def extract(path):
    names = subprocess.check_output(["nm", path], text=True)
    symbol, = re.findall(r"^([0-9a-f]+) [tT] mylib::next\.thunk$", names, re.M)
    layout = subprocess.check_output(["otool", "-l", path], text=True)
    base = int(re.search(r"sectname __text\s+segname __TEXT\s+addr (0x\w+)", layout)[1], 16)
    start = int(symbol, 16) - base + 28
    code = section(path.read_bytes())
    if start < 28 or code[start:start+28] != expected:
        raise ValueError(f"unexpected mylib::next lowering in {path}")


subprocess.run([sys.executable, "-B", here / "test_boundary.py"], check=True)
if args.artifacts:
    mir, verdict, obj, exe = args.artifacts
    caller, callee = verify(mir, verdict)
    for path in (obj, exe):
        extract(path)
    print("Matched seven native words in both artifacts", flush=True)
else:
    from test_boundary import APP, LIB
    caller, callee = APP[22:], LIB[24:]


def payload_proof(caller, callee):
    return (here / "Payload.antt").read_text() + f"""
abbrev pub caller : List ℕ
caller = [ {", ".join(map(str, caller))} ]

abbrev pub callee : List ℕ
callee = [ {", ".join(map(str, callee))} ]

pub actual : evaluate (argument caller) (increment callee)
    ≡ some (int u8 (pos (result 0xB10004C6 41)))
actual = decoded-add caller callee 41 1 0xB10004C6 refl refl omega encoding
"""


payload = payload_proof(caller, callee)
steps = here.parent / "M7-steps"
config = json.loads((steps / "antt-project.json").read_text())
config["name"] = "MirStep"
config["mounts"] = {k: str((steps / v).resolve()) for k, v in config["mounts"].items()}
with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    (folder / "antt-project.json").write_text(json.dumps(config))
    src = folder / "src"
    src.mkdir()
    path = src / "Increment.antt"
    (src / "Lib.antt").write_text(payload)
    path.write_text(model)
    cmd = [os.environ["ANTT"], "check", "--no-cache", "-j", "1", src]
    subprocess.run(cmd, check=True)
    # Mutate the bytes inside the proof input, after the envelope checks.
    for name, offset, reason in [
        ("caller", 30, "wrong target ID"),
        ("caller", 47, "argument 40"),
        ("callee", 37, "wrapping mode"),
        ("callee", 45, "wrong increment"),
        ("callee", 46, "out-of-range literal"),
    ]:
        bodies = {"caller": bytearray(caller), "callee": bytearray(callee)}
        bodies[name][offset] ^= 1
        (src / "Lib.antt").write_text(payload_proof(**bodies))
        bad = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if bad.returncode != 1 or "in `actual`" not in bad.stdout:
            raise ValueError(f"expected rejection of {reason}: {bad.stdout[:600]}")
        print("AnTT rejected", reason)
    (src / "Lib.antt").write_text(payload)
    # Compare every byte literal with an independent assembler.
    asm = folder / "bytes.s"
    obj = folder / "bytes.o"
    asm.write_text(".text\n" + "".join(f"adds x6, x6, #{k}\n" for k in range(256)))
    subprocess.run(["clang", "-arch", "arm64", "-c", asm, "-o", obj], check=True)
    actual = struct.unpack("<256I", section(obj.read_bytes()))
    for k, word in enumerate(actual):
        if word != 0xB1000000 + 1024 * k + 198:
            raise ValueError(f"unexpected ADDS encoding at {k}: {word:#x}")
    print("Apple assembler matched all 256 byte literals")
    path.write_text(model.replace("x + k < 256", "x + k < 257"))
    bad = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if bad.returncode != 1 or "in `byte-add`" not in bad.stdout:
        raise ValueError(f"expected rejection of an overflowing sum: {bad.stdout[:600]}")
    print("AnTT rejected accepting 256 as a byte sum")
    # Increase the immediate by one in every reference to the emitted word.
    path.write_text(model.replace(words[4], "0xB10008C6"))
    bad = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if bad.returncode != 1 or "in `encoding`" not in bad.stdout:
        raise ValueError(f"expected AnTT to reject the altered immediate: {bad.stdout[:500]}")
    print("AnTT rejected ADDS #2")
