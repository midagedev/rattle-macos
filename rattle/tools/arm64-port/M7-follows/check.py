# SPDX-License-Identifier: Apache-2.0
"""Check the original `Follows` for an ARM64 chip, then break the encoding."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

here = Path(__file__).resolve().parent
mount = here.parents[2] / "build/mounts/assembler"


def between(text, start, end, new):
    i = text.index(start)
    return text[:i] + new + (text[text.index(end, i):] if end else "")


def replaced(text, *pairs):
    for old, new in zip(pairs[::2], pairs[1::2]):
        if text.count(old) != 1:
            raise ValueError(old)
        text = text.replace(old, new)
    return text


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    shutil.copytree(mount / "src", root / "src")
    config = json.loads((mount / "antt-project.json").read_text())
    config["mounts"] = {k: "." if v == "." else str((mount / v).resolve()) for k, v in config["mounts"].items()}
    (root / "antt-project.json").write_text(json.dumps(config))
    specs = root / "src/specs"
    # Only the bytes and the covered forms change here.
    text = (specs / "Encoding.antt").read_text()
    text = between(text, "abbrev pub InRange", "abbrev pub xmm_number", (here / "src/Forms.txt").read_text() + "\n")
    text = between(text, "unfoldable pub encode", None, (here / "src/Words.txt").read_text())
    for old, new in [("Integer use ℤ", "Integer use ℤ, negsuc, pos"), ("from Prim.Native.Nat use ℕ,", "from Prim.Native.Nat use suc, zero, ℕ,"),
                     ("Load, LoadAddress,", "Load, LoadAcquire, LoadAddress,"), ("Store, StoreWide,", "Store, StoreRelease, StoreWide,"),
                     ("std.Bool use Bool, not,", "std.Bool use Bool, cond, false, true, not,"),
                     ("from std.List use []", "from std.Logic use ◌⊎◌\nfrom std.Path use ◌≡◌\nfrom std.List use List, []")]:
        if text.count(old) != 1:
            raise ValueError(old)
        text = text.replace(old, new)
    encoding = specs / "Encoding.antt"
    encoding.write_text(text)
    shutil.copy(here / "src/Arm64.antt", specs)
    shutil.copy(here / "src/Ordered.antt", specs)
    # The ARM64 assembler has x86's instructions and a few more. Its own `Targets` says which make an atomic access.
    arm64 = here.parents[2] / "compiler/backend/arm64/assembler"
    awk = subprocess.run(["gawk", "-f", str(here.parents[2] / "bootstrap/mounts/types.awk")], check=True, text=True,
                         input="#file instruction-. .*\n" + (arm64 / "src/instruction.rt").read_text(), stdout=subprocess.PIPE)
    types = root / "src/types.antt"
    types.write_text(between(types.read_text(), "\npub data instruction-Register", None, awk.stdout))
    instructions = specs / "Instructions.antt"
    instructions.write_text(replaced(instructions.read_text(), "Less, LessOrEqual, Load, LoadAddress,", "Less, LessOrEqual, Load, LoadAcquire, LoadAddress,", "Store, StoreWide,", "Store, StoreRelease, StoreWide,"))
    targets = specs / "Targets.antt"
    original = (arm64 / "specs/Targets.antt").read_text()
    targets.write_text(original)
    # What the two do on the small machine. ARM64 wants the address aligned.
    machine = specs / "Machine.antt"
    text_of = replaced(machine.read_text(), "Less,\n    LessOrEqual, Load,", "Less,\n    LessOrEqual, Load, LoadAcquire,", "Store, StoreWide,", "Store, StoreRelease, StoreWide,",
        "execute (ZeroExtend r w)", "execute (LoadAcquire r w a) _ _ s = set_register r (load (byte_count w) (effective a s) s.bytes) s\nexecute (StoreRelease w a r) _ _ s = set_bytes (byte_count w) (effective a s) (s.register r) s\nexecute (ZeroExtend r w)",
        "access_of (LoadWide a) s", "access_of (LoadAcquire _ w a) s = some (reads (range (effective a s) (byte_count w)))\naccess_of (StoreRelease w a _) s = some (writes (range (effective a s) (byte_count w)))\naccess_of (LoadWide a) s",
        "CanExecute Ud2 _ _", "CanExecute (LoadAcquire _ w a) _ s = effective a s % byte_count w ≡ 0\nCanExecute (StoreRelease w a _) _ s = effective a s % byte_count w ≡ 0\nCanExecute Ud2 _ _")
    machine.write_text(text_of)
    index = root / "src/specs.antt"
    index.write_text(index.read_text() + "pub mod Arm64\npub mod Ordered\n")

    def check(name):
        run = subprocess.run([os.environ["ANTT"], "check", "--no-cache", "-j", "1", f"src/specs/{name}.antt"],
                             cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return run.returncode, run.stdout

    for name in ("Lemmas/Running", "Arm64"):
        code, output = check(name)
        if code or " 0 rejected, 0 with holes" not in output:
            raise SystemExit(output[:2000])
        print(f"Accepted {name}", flush=True)
    for old, new in [("65536 * home from + home r", "65536 * home r + home from"), ("0xAA0003E0", "0xAA2003E0"),
                     ("0x14000000 + (distance + 4) % 2 ^ 28", "0x14000000 + distance % 2 ^ 28"), ("home Rax = 6", "home Rax = 7"),
                     ("0x9BC07CD0", "0x9B407CD0"), ("0xAA1003E2", "0xAA1003E6"),
                     ("code_of Below = 3", "code_of Below = 2"), (", 0xD500401F ]", " ]"),
                     ("65537 * home r + 4096 * code_of c + 32 * home from", "65536 * home from + 4096 * code_of c + 33 * home r"),
                     ("% 2 ^ 21 / 4 * 32", "% 2 ^ 20 / 4 * 32"),
                     ("transfer 1 width r a", "transfer 0 width r a"), ("transfer 0 width r a", "transfer 1 width r a"),
                     ("size_of Bits32 = 2", "size_of Bits32 = 3"), ("= 511 - n", "= 512 - n"),
                     ("/ 2 ^ size_of width) 4096", "/ 2 ^ size_of width) 8192"), ("0x38000000", "0x38200000"),
                     ("0xF2800000", "0xD2800000"), ("0x92800000", "0xD2800000"),
                     ("2 ^ 64 - (n + 1)", "2 ^ 64 - n"), ("(kept d v 1 2)", "(kept d v 1 1)"),
                     ("0xD2800000 + 32 * (v", "0x92800000 + 32 * (v"),
                     ("words_of (CallIndirect r) = [ 0x100000B1", "words_of (CallIndirect r) = [ 0x10000091"),
                     ("words_of (Relative Call distance) = [ 0x100000B1, 0xD10023FF", "words_of (Relative Call distance) = [ 0x100000B1, 0xD10043FF"),
                     ("0x94000000", "0x14000000"), ("0xD63F0000", "0xD61F0000"),
                     ("0xF940021E", "0xF9400210"), ("0x910023FF", "0x910043FF"),
                     ("ordered 1 width r a", "ordered 0 width r a"), ("ordered 0 width r a", "ordered 1 width r a"),
                     ("0x089FFC00", "0x089F7C00")]:
        if text.count(old) != 1:
            raise ValueError(old)
        encoding.write_text(text.replace(old, new))
        code, output = check("Arm64")
        if code != 1 or "rejected" not in output:
            raise SystemExit(f"accepted {new}")
        print(f"Rejected {new}", flush=True)
    encoding.write_text(text)
    for old, new in [("IsShared (LoadAcquire _ _ _) = Unit", "IsShared (LoadAcquire _ _ _) = Unit\nIsShared (Load _ _ _) = Unit"),
                     ("IsShared (StoreRelease _ _ _) = Unit", "IsShared (StoreRelease _ _ _) = Unit\nIsShared (Store _ _ _) = Unit")]:
        targets.write_text(replaced(replaced(original, "LoadAcquire, Mov,", "Load, LoadAcquire, Mov,", "Rsp, StoreRelease,", "Rsp, Store, StoreRelease,"), old, new))
        code, output = check("Arm64")
        if code != 1 or "rejected" not in output:
            raise SystemExit("accepted a plain access as atomic")
        print(f"Rejected {new.splitlines()[-1]}", flush=True)
