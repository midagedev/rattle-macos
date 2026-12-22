# SPDX-License-Identifier: Apache-2.0
"""Check the original `Follows` for an ARM64 chip, then break the encoding."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

here = Path(__file__).resolve().parent
mount = here.parents[2] / "build/mounts/assembler"


# A wrong encoding of each form, as a change to Forms.txt or Words.txt.
mutants = [
    # Jumps, calls and returns.
    ("(distance + 4) % 2 ^ 28 / 4 ]\nwords_of (Load r", "distance % 2 ^ 28 / 4 ]\nwords_of (Load r"),
    ("% 2 ^ 21 / 4 * 32", "% 2 ^ 20 / 4 * 32"),
    ("words_of (CallIndirect r) = [ 0x100000B1", "words_of (CallIndirect r) = [ 0x10000091"),
    ("words_of (Relative Call distance) = [ 0x100000B1, 0xD10023FF", "words_of (Relative Call distance) = [ 0x100000B1, 0xD10043FF"),
    ("0x94000000", "0x14000000"), ("0xD63F0000", "0xD61F0000"),
    ("0xF940021E", "0xF9400210"), ("0x910023FF", "0x910043FF"),
    ("[ 0xD61F0000 + 32 * home r ]", "[ 0xD61F0000 + home r ]"),
    # Registers, conditions and numbers.
    ("home Rax = 6", "home Rax = 7"),
    ("65536 * home from + home r ]", "65536 * home r + home from ]"), ("0xAA0003E0", "0xAA2003E0"),
    ("[ fields 0x488 0 0 (home from) (home r) ]", "[ fields 0x488 0 0 (home r) (home from) ]"),
    ("code_of Below = 3", "code_of Below = 2"),
    ("65537 * home r + 4096 * code_of c + 32 * home from", "65536 * home from + 4096 * code_of c + 33 * home r"),
    ("(0xF2800000 + 2 ^ 21 * k", "(0xD2800000 + 2 ^ 21 * k"), ("[ 0x92800000 + 32 * n", "[ 0xD2800000 + 32 * n"),
    ("2 ^ 64 - (n + 1)", "2 ^ 64 - n"), ("(kept d v 1 2)", "(kept d v 1 1)"),
    ("(0xD2800000 + 32 * (v % 65536)", "(0x92800000 + 32 * (v % 65536)"),
    ("(0xD2A00000 + 32 * (n / 65536)", "(0xD2C00000 + 32 * (n / 65536)"),
    ("(65535 - n / 65536)", "(65536 - n / 65536)"), ("(0x92A00000 + 32 * (n / 65536)", "(0x92800000 + 32 * (n / 65536)"),
    # Loads and stores.
    ("words_of (Load r width a) = access_words 1", "words_of (Load r width a) = access_words 0"),
    ("(access_words 0 width", "(access_words 1 width"),
    ("words_of (Mov r (Mem a)) = access_words 1 Bits64", "words_of (Mov r (Mem a)) = access_words 1 Bits32"),
    ("operand_words (Mem a) rest = access_words 1 Bits64", "operand_words (Mem a) rest = access_words 1 Bits32"),
    ("size_of Bits32 = 2", "size_of Bits32 = 3"), ("= 511 - n", "= 512 - n"),
    ("/ 2 ^ size_of width) 4096", "/ 2 ^ size_of width) 8192"), ("(0x38000000 +", "(0x38200000 +"),
    ("0x38316800", "0x38314800"), ("0x38316800", "0x38317800"),
    ("ordered 1 width r a", "ordered 0 width r a"), ("ordered 0 width r a", "ordered 1 width r a"),
    ("0x089FFC00", "0x089F7C00"),
    # SP.
    ("(fields 0x488 0 0 31 scratch", "(fields 0x488 0 0 31 (33 - scratch)"),
    ("(fields 0x488 0 0 16 31", "(fields 0x488 0 0 17 31"), ("(fields (high + 1) m 24 31 d)", "(fields high m 0 31 d)"),
    # Sums.
    (" (writes_sp r [ 0xD500401F ])", " (writes_sp r [])"),
    ("cond is_sum 0x162 0x1E2", "cond is_sum 0x162 0x162"), ("cond is_sum 0x1E2 0x162", "cond is_sum 0x1E2 0x122"),
    ("(4096 + size / 4096)", "(size / 4096)"), ("fits_sum size = ltb size 4096", "fits_sum size = ltb size 8192"),
    ("words_of (Alu Cmp r from) = sum_words false r from 31", "words_of (Alu Cmp r from) = sum_words false r from 17"),
    ("[ 0xD500401F, fields 0x5D0", "[ fields 0x5D0"), ("(home r) (home r), 0xD500401F ]", "(home r) (home r) ]"),
    ("fields 0x5D0", "fields 0x4D0"), ("fields 0x7D0", "fields 0x6D0"), ("fields 0x7D0", "fields 0x5D0"),
    # Logic.
    ("[ fields 0x750 m 0 r r ]", "[ fields 0x450 m 0 r r ]"), ("[ fields 0x550 m", "[ fields 0x650 m"), ("[ fields 0x650 m", "[ fields 0x550 m"),
    ("fields 0x550 m 0 r r, fields 0x750 r 0 r 31", "fields 0x550 m 0 r r, fields 0x750 m 0 r 31"),
    # Addresses.
    ("steps 0x122 k far", "steps 0x162 k far"), ("steps 0x1A2 (suc k)", "steps 0x1A2 k"),
    ("(size % 4096) d d", "(size % 4096) n d"), ("fields 0x459 16 56 n d", "fields 0x459 16 24 n d"),
    ("fields 0x459 16 48", "fields 0x459 16 56"), ("+ 2 ^ 29 * (field % 4)", "+ 2 ^ 28 * (field % 4)"),
    # Fields of bits, and shifts.
    ("words_of (ZeroExtend r width) = [ bitfield 0x34D", "words_of (ZeroExtend r width) = [ bitfield 0x24D"),
    ("words_of (SignExtend r width) = [ bitfield 0x24D", "words_of (SignExtend r width) = [ bitfield 0x34D"),
    ("last_bit Bits16 = 15", "last_bit Bits16 = 16"),
    ("4 * code_of (inverse c) + 1", "4 * code_of c + 1"), ("bitfield 0x2CD", "bitfield 0x34D"),
    ("words_of Cqo = [ bitfield 0x24D", "words_of Cqo = [ bitfield 0x34D"),
    ("fields 0x4D6 3 8", "fields 0x4D6 3 9"), ("fields 0x4D6 3 9", "fields 0x4D6 3 10"), ("fields 0x4D6 3 10", "fields 0x4D6 3 11"),
    ("((64 - count % 64) % 64)", "(count % 64)"),
    ("words_of (ShiftImm Shr r count) = [ bitfield 0x34D", "words_of (ShiftImm Shr r count) = [ bitfield 0x24D"),
    ("words_of (ShiftImm Sar r count) = [ bitfield 0x24D", "words_of (ShiftImm Sar r count) = [ bitfield 0x34D"),
    ("fields 0x49E (home r) (count % 64)", "fields 0x49E 31 (count % 64)"),
    ("0x0E205A10", "0x0E605A10"), ("0x0E31BA10", "0x0E71BA10"),
    ("[ fields 0x6D6 0 4 (home from)", "[ fields 0x6D6 0 5 (home from)"), ("[ fields 0x6D6 0 0 (home from)", "[ fields 0x6D6 0 2 (home from)"),
    # Products and quotients.
    ("fields 0x4D8 (operand from) 31", "fields 0x4D8 (operand from) 30"),
    ("0x9BC07CD0", "0x9B407CD0"), ("0xAA1003E2", "0xAA1003E6"),
    ("words_of (Idiv r) = [ fields 0x4D6 (home r) 3", "words_of (Idiv r) = [ fields 0x4D6 (home r) 2"),
    ("words_of (Div r) = [ fields 0x4D6 (home r) 2", "words_of (Div r) = [ fields 0x4D6 (home r) 3"),
    ("0xD5033FDF", "0xD503201F"),
]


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
    modules = ["Ordered", "Integers", "Arm64", "Steps", "Operands", "IntegerForms", "BitForms", "Theorem"]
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

    for name in ("Lemmas/Running", "Theorem"):
        code, output = check(name)
        if code or " 0 rejected, 0 with holes" not in output or "not accepted" in output:
            raise SystemExit(output[:2000])
        print(f"Accepted {name}", flush=True)

    def refuses(wrong):
        """A proof has to fail, not the changed file itself."""
        code, output = check("Theorem")
        proofs = "|".join(modules)
        if code != 1 or not re.search(rf"^src/specs/({proofs})\.antt:\d+:\d+: (?!Scope|NoModule|Parse)\w+:", output, re.M) \
                or re.search(r"^src/specs/(Encoding|Targets)\.antt:\d+:\d+: (?!warning)", output, re.M):
            raise SystemExit(f"not rejected by a proof: {wrong}\n{output[:1500]}")
        print(f"Rejected {wrong}", flush=True)

    for old, new in mutants:
        encoding.write_text(replaced(text, old, new))
        refuses(new)
    encoding.write_text(text)
    for old, new in [("IsShared (LoadAcquire _ _ _) = Unit", "IsShared (LoadAcquire _ _ _) = Unit\nIsShared (Load _ _ _) = Unit"),
                     ("IsShared (StoreRelease _ _ _) = Unit", "IsShared (StoreRelease _ _ _) = Unit\nIsShared (Store _ _ _) = Unit")]:
        targets.write_text(replaced(replaced(original, "LoadAcquire, Mov,", "Load, LoadAcquire, Mov,", "Rsp, StoreRelease,", "Rsp, Store, StoreRelease,"), old, new))
        refuses(new.splitlines()[-1])
