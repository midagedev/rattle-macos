# SPDX-License-Identifier: Apache-2.0
"""Check the straight-line Mid coalescer and reject unsafe model/source variants."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

here = Path(__file__).resolve().parent


def compact(src):
    return re.sub(r"\s+", "", re.sub(r"//[^\n]*", "", src))


def binding(src):
    for section in [
        """let mut shared = [false; 16];
        let mut next = 0u32;
        for i in 0..64 {
            if homes[i] < 16 { next += 1; }
        }
        for inst in insts {""",
        """if dst.id >= 64 { return None; }
        if coalesce {
            if let Some(d) = home(dst, homes) {
                if shared[d as usize] { return None; }
            } else if let Inst::Move { src: Operand::Reg { reg }, .. } = row {
                let n = home(reg, homes)?;
                homes[dst.id as usize] = n;
                shared[n as usize] = true;
                continue;
            }
        }
        if home(dst, homes).is_none() {
            if next >= 16 { return None; }
            homes[dst.id as usize] = next;
            next += 1;
        }
        let d = home(dst, homes)?;""",
        """if folds && f.nblocks == 1 && matches!(block.term, mid::Term::Return { .. }) {
            let mut trial = Vec::new();
            let mut aliases = homes;
            if emit(&mut trial, &mut aliases, insts, folds, true).is_some() {
                homes = aliases;
                *words = trial;
            } else {
                emit(words, &mut homes, insts, folds, false)?;
            }
        } else {
            emit(words, &mut homes, insts, folds, false)?;
        }""",
        """let out = home(result, homes)?;
        if out != 0 { words.push(data::mov_reg(Size::X, 0, out)); }
        words.push(arm64_encode::branch::ret());""",
        """if d != n { words.push(data::mov_reg(Size::X, d, n)); }""",
        """let mut homes = [16u32; 64];
        for i in 0..f.params.len as usize {
            let id = f.results[p + i].id as usize;
            if id >= 64 || homes[id] != 16 { return None; }
            homes[id] = i as u32;
        }""",
    ]:
        if compact(src).count(compact(section)) != 1:
            raise ValueError(f"review changed selector fragment: {section[:50]}")


def replace(src, old, new):
    if src.count(old) != 1:
        raise ValueError(old)
    return src.replace(old, new)


def main():
    src = (here.parent/"M6-o3/select.rt").read_text()
    binding(src)
    for old, new in [
        ("folds && f.nblocks == 1", "folds"),
        ("if shared[d as usize]", "if !shared[d as usize]"),
        ("shared[n as usize] = true", "shared[n as usize] = false"),
        ("&mut trial, &mut aliases", "&mut trial, &mut homes"),
        ("*words = trial", "*words = Vec::new()"),
        ("if d != n { words.push(data::mov_reg(Size::X", "if d != n { words.push(data::mov_reg(Size::W"),
    ]:
        bad = replace(src, old, new)
        try:
            binding(bad)
        except ValueError:
            print("Rejected source", new)
        else:
            raise ValueError(new)
    model = (here/"src/Lib.antt").read_text()
    project = json.loads((here/"antt-project.json").read_text())
    project["mounts"] = {k: str((here/v).resolve()) for k, v in project["mounts"].items()}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"antt-project.json").write_text(json.dumps(project))
        path = root/"src/Lib.antt"
        path.parent.mkdir()
        path.write_text(model)
        cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-advice", "src/Lib.antt"]
        subprocess.run(cmd + ["--no-cache"], cwd=root, check=True, timeout=120)
        for old, new, target in [
            ("(put v dst (v src))", "(put v dst (v dst))", "coalesce"),
            ("(put x reg value)", "(put x reg (value + 1))", "write"),
            ("(eqb p r) true", "(eqb p r) false", "mark-copy"),
            ("(next + 1) next", "next next", "fresh-write"),
            ("(shared (h d) ≡ false)))", "(shared (h d) ≡ true)))", "simulate"),
            ("run next (put h d (h s))", "run next (put h d next)", "simulate"),
            ("(f (x (h a)) (x (h b)))", "(f (x (h b)) (x (h a)))", "simulate"),
            ("calc d s s (λ a b. a)", "calc d s s (λ a b. a % 4294967296)", "original"),
            ("0xAA0003E0 + 65536 * n in", "0xAA0003E1 + 65536 * n in", "finish"),
            ("(hazard 0) 1 ≡ 8", "(hazard 0) 1 ≡ 7", "counterexamples"),
            ("input chain 3 ≡ 21", "input chain 3 ≡ 14", "fixture"),
        ]:
            path.write_text(replace(model, old, new))
            result = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=120)
            output = result.stdout + result.stderr
            if result.returncode != 1 or f"in `{target}`" not in output:
                raise ValueError((target, output[:500]))
            print("Rejected", target, new)


if __name__ == "__main__":
    main()
