# SPDX-License-Identifier: Apache-2.0
"""Check the original `Follows` for an ARM64 chip, then break the encoding."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
import hardware

here = Path(__file__).resolve().parent
package = here.parents[2]
mount = package / "build/mounts/assembler"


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
    config["mounts"].update({name: str(package / folder) for name, folder in (("RattleSep", "logic/sep"),)})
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
    modules = ("State", "FloatWords", "Arm64", "Ordered", "Floats")
    for name in modules:
        shutil.copy(here / f"src/{name}.antt", specs)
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
    index.write_text(index.read_text() + "".join(f"pub mod {name}\n" for name in modules))

    def check(name):
        run = subprocess.run([os.environ["ANTT"], "check", "--no-cache", "-j", "1", f"src/specs/{name}.antt"],
                             cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return run.returncode, run.stdout

    def breaks(name, file, text, old, new):
        if text.count(old) != 1:
            raise ValueError(old)
        file.write_text(text.replace(old, new))
        code, output = check(name)
        if code != 1 or "rejected" not in output or " 0 rejected" in output:
            raise SystemExit(f"accepted {new}")
        print(f"Rejected {new}", flush=True)

    for name in ("Lemmas/Running", "Arm64", "Floats"):
        code, output = check(name)
        if code or " 0 rejected, 0 with holes" not in output:
            raise SystemExit(output[:2000])
        print(f"Accepted {name}", flush=True)
    hardware.main(root, os.environ["ANTT"])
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
        breaks("Arm64", encoding, text, old, new)
    for old, new in [("0x9E670000", "0x9E660000"), ("0x1E260000", "0x1E270000"), ("0x9E660000", "0x1E260000"),
                     ("type_of Double = 0x400000", "type_of Double = 0xC00000"), ("0x1E202800", "0x1E203800"),
                     ("0x1E203800", "0x1E202800"), ("0x1E200800", "0x1E208800"),
                     ("0x1E201800 + 65536 * m + 33 * d", "0x1E201800 + 65536 * d + 32 * m + d"), ("0x1E21C000", "0x1E214000"),
                     ("0x1E244000", "0x1E264000"), ("0x1E254000", "0x1E24C000"), ("0x1E24C000", "0x1E254000"),
                     ("0x1E25C000", "0x1E27C000"), ("0x1F000000", "0x1F008000"),
                     ("1025 * xmm_number sum + 32 * xmm_number x", "1024 * xmm_number x + 33 * xmm_number sum"),
                     ("0x1E22C000", "0x1E224000"), ("0x1E624000", "0x1E62C000"),
                     ("0x1E202000 + 65536 * xmm_number y + 32 * xmm_number x", "0x1E202000 + 65536 * xmm_number x + 32 * xmm_number y"),
                     ("0x1E202000", "0x1E202008"), ("0xDA9F73F0", "0xDA9F63F0"), (", 0xD500405F", ""), ("0xBA000609", "0xBA000601"),
                     ("0x9E220000", "0x9E230000"), ("0x9E380000", "0x9E390000"), ("0xD240F811", "0xD240FC11"), ("0xDAC01231", "0xDAC01631"),
                     ("0xD346FE31", "0xD345FE31"), ("0x5E20E410", "0x7E20E410"), ("0x1E260210", "0x1E270210"), ("0x93407E10", "0xD3407E10"),
                     ("0x9E660210", "0x9E670210"), ("0x8A100000", "0xAA100000"), ("0xD2F00011", "0xD2E00011"), ("0x8A300231", "0x8A100231"),
                     ("0xAA110000", "0x8A110000"),
                     ("0xAD407C1E", "0xAD007C1E"), ("0xAD007C1E", "0xAD00781F"), ("0xAD40741C", "0xAD40701D"), ("= 128 - (n + 1) / 16", "= 64 - (n + 1) / 16"),
                     ("× (n < 1024)\nIsPaired (negsuc", "× (n < 2048)\nIsPaired (negsuc"), ("0x6EFC8FDE", "0x6EFD8FDE"), ("0x6EFD8FFF", "0x4EFD8FFF"),
                     ("0x6F4107DC", "0x6F4207DC"), ("0x6F4107FD", "0x6F4107DD"), ("0x9E660390", "0x9E6603B0"), ("0x4E183F91", "0x4E083F91"),
                     ("0xAA110610", "0xAA110A10"), ("0x9E6603B1", "0x9E660391"), (", 0xAA110A10", ", 0xAA110E10"), ("0x4E183FB1", "0x4E183F91"),
                     ("0xAA110E00", "0xAA110A00"), ("0x4E08041E", "0x4E18041E"), ("0x4E08041F", "0x4E08041E"), ("0xD503201F", "0xD500401F")]:
        breaks("Floats", encoding, text, old, new)
    encoding.write_text(text)
    for old, new in [("IsShared (LoadAcquire _ _ _) = Unit", "IsShared (LoadAcquire _ _ _) = Unit\nIsShared (Load _ _ _) = Unit"),
                     ("IsShared (StoreRelease _ _ _) = Unit", "IsShared (StoreRelease _ _ _) = Unit\nIsShared (Store _ _ _) = Unit")]:
        targets.write_text(replaced(replaced(original, "LoadAcquire, Mov,", "Load, LoadAcquire, Mov,", "Rsp, StoreRelease,", "Rsp, Store, StoreRelease,"), old, new))
        code, output = check("Arm64")
        if code != 1 or "rejected" not in output:
            raise SystemExit("accepted a plain access as atomic")
        print(f"Rejected {new.splitlines()[-1]}", flush=True)
