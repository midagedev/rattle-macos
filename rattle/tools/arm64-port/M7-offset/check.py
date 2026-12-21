# SPDX-License-Identifier: Apache-2.0
"""Require review on changes to the Rattle operations modelled by Lib.antt."""
import os
from pathlib import Path
import subprocess

here = Path(__file__).resolve().parent
encode = here.parents[2] / "compiler/backend/arm64/encode/src"
m6 = here.parent / "M6"


def require(path, snippet):
    if " ".join(path.read_text().split()).count(" ".join(snippet.split())) != 1:
        raise SystemExit(f"Review M7-offset arithmetic against {path}: {snippet}")


require(m6 / "enable.py", "if width == 4 && self.native.offset32(rd, base, from.offset.cast_signed())")
require(m6 / "offset.rt", """
    if rd == SP || rn == SP { return false; }
    let Some(field) = imm::arith(offset.unsigned_abs() as u64) else { return false; };
    let op = if offset < 0 { Arith::Sub } else { Arith::Add };
    self.put(data::arith_imm(Size::W, op, rd, rn, field));
    true
""")
require(encode / "imm.rt", """
    pub fn arith(value: u64) -> Option<u32> {
        if value < 0x1000 { return Some(value as u32); }
        if (value & 0xFFF) == 0 && value < 0x100_0000 {
            return Some(0x1000 | (value >> 12) as u32);
        }
        None
    }
""")
require(encode / "data.rt", "Arith::Add => 0,")
require(encode / "data.rt", "Arith::Sub => 0x4000_0000,")
require(encode / "data.rt", """
    sf(s) | arith_bits(op) | 0x1100_0000 | field(imm, 13) << 10 | reg(rn) << 5 | reg(rd)
""")
subprocess.run([os.environ["ANTT"], "check", "-j", "1", "--no-cache", here / "src"], check=True)
