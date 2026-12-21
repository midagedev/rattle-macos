# SPDX-License-Identifier: Apache-2.0
"""Bind Mid's home table proof to the current internal calling convention."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

here = Path(__file__).resolve().parent
backend = here.parents[2] / "compiler/backend"


def compact(source):
    return re.sub(r"\s+", "", re.sub(r"//[^\n]*", "", source))


def require(source, fragment):
    if compact(source).count(compact(fragment)) != 1:
        raise ValueError(f"review changed source: {fragment[:55]}")


def extract(native, selector, adapter, baseline, slots, assembler):
    arities = "1 | 2 | 3 | 4 | 5 | 6"
    require(native, f'if !matches!(function.parameters.len(), {arities}) {{ return Err("arity"); }}')
    require(selector, f'|| !matches!(f.params.len, {arities}) || !mid_func::shape::fits(f) {{ return None; }}')
    require(selector, """
        for i in 0..f.nregs {
            if f.classes[i] != ids::Class::Int { return None; }
        }
        let p = f.params.first as usize;
        let mut homes = [16u32; 64];
        for i in 0..f.params.len as usize {
            let id = f.results[p + i].id as usize;
            if id >= 64 || homes[id] != 16 { return None; }
            homes[id] = i as u32;
        }
        let mut reached = [false; 64];
        let mut words = Vec::new();
        if !walk(f, ids::ENTRY, &mut reached, &mut words, homes, folds, [0; 64], 0)?
    """)
    require(adapter, """
        w & 0xffc003ff == 0xd10003a6 && (w >> 10) & 15 == 0
    """)
    require(adapter, """
        if b.len() < 28 || word(b, 0) != 0xa9bf7bfd || word(b, 1) != 0x910003fd
            || !frame_word(word(b, 2))
            || word(b, 3) != 0xeb1b00df
            || word(b, 4) != 0x5400004a || word(b, 5) >> 26 != 5 || word(b, 6) != 0x910000df {
            return None;
        }
    """)
    require(adapter, "let mut bytes = b[..28].to_vec();")
    names = re.search(r"constWORD_REGISTERS:\[Register;6\]=\[([^]]+)\];", compact(baseline))[1].split(",")
    if len(names) != 6 or len(set(names)) != 6:
        raise ValueError("argument register count or alias")
    require(slots, "match index {" + "".join(
        f"{i if i < 5 else '_'} => {name}," for i, name in enumerate(names)) + "}")
    body = assembler.split("pub fn number(r: Register) -> u32 {", 1)[1].split("\n}", 1)[0]
    entries = re.findall(r"Register::(\w+)\s*=>\s*(\d+),", body)
    mapping = dict(entries)
    if len(entries) != len(mapping):
        raise ValueError("ambiguous map")
    value = "16"
    for i, name in reversed(list(enumerate(names))):
        value = f"cond (eqb i {i}) {mapping[name]} ({value})"
    return f"""abbrev pub physical : ℕ → ℕ
physical i = {value}

abbrev pub scratch : ℕ
scratch = {mapping['Rax']}

abbrev pub frame : ℕ
frame = 0xd10003a6

abbrev pub setup : ℕ
setup = 0x910003fd"""


def main():
    sources = [p.read_text() for p in [
        here.parent/"M6-native/native.rt", here.parent/"M6-o3/select.rt", here.parent/"M6-abi/adapter.rt",
        backend/"codegen/baseline/src/call.rt", backend/"codegen/baseline/src/call/slots.rt",
        backend/"arm64/assembler/src/encode.rt"]]
    table = extract(*sources)
    model = (here/"mid.antt").read_text().replace("-- SOURCE TABLE", table)
    project = json.loads((here/"antt-project.json").read_text())
    project["mounts"] = {k: str((here/v).resolve()) for k, v in project["mounts"].items()
                         if k in {"std", "native"}}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"antt-project.json").write_text(json.dumps(project))
        path = root/"src/Lib.antt"
        path.parent.mkdir()
        path.write_text(model)
        cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-advice", "src/Lib.antt"]
        subprocess.run(cmd + ["--no-cache"], cwd=root, check=True, timeout=120)
        for before, after, expected in [
            ("cond (eqb i 5) 5", "cond (eqb i 5) 6", "convention"),
            ("cond (eqb i 1) 1", "cond (eqb i 1) 0", "convention"),
            ("(ids n) n", "(ids n) (suc n)", "lookup"),
            ("(table ids i (ids i) ≡ 16)", "(table ids i (ids i) ≤ 16)", "lookup"),
            ("frame = 0xd10003a6", "frame = 0xd10003a5", "frame-fields"),
            ("setup = 0x910003fd", "setup = 0x910003e1", "frame-fields"),
            ("set-reg with-fp (sub % 32)", "set-reg with-fp 5", "mid-input"),
            ("scratch = 6", "scratch = 5", "frame-fields"),
            ("(args n)", "(args (suc n))", "placed"),
            ("1 ≤ n → n ≤ 6", "1 ≤ n → n ≤ 7", "mid-input"),
            ("fp - imm", "fp + imm", "clobber"),
        ]:
            if model.count(before) != 1:
                raise ValueError(before)
            path.write_text(model.replace(before, after))
            run = subprocess.run(cmd, cwd=root, timeout=120, text=True, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT)
            if run.returncode != 1 or f"in `{expected}`" not in run.stdout:
                raise ValueError((expected, run.stdout[:400]))
            print("Rejected", expected, after)

    for i, before, after in [
        (0, "| 5 | 6)", "| 5 | 6 | 7)"),
        (1, "id >= 64 || homes[id] != 16", "id >= 64"),
        (1, "homes[id] = i as u32", "homes[id] = i as u32 + 1"),
        (2, "0xffc003ff", "0xffc003f0"),
        (3, "R8, R9", "R9, R8"),
        (4, "_ => R9,", "_ => R8,"),
    ]:
        altered = sources.copy()
        if before not in altered[i]:
            raise ValueError(before)
        altered[i] = altered[i].replace(before, after)
        try:
            extract(*altered)
        except ValueError:
            print("Rejected source", after)
        else:
            raise ValueError(f"missed change to {before}")


if __name__ == "__main__":
    main()
