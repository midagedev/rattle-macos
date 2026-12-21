# SPDX-License-Identifier: Apache-2.0
"""Add the optional native strength reduction to an already staged Quick build."""
from pathlib import Path
import sys

tree = Path(sys.argv[1]).resolve() / "tree"
if (tree / ".git").exists() or not (tree / "rattle/tools/release/build-native.sh").is_file():
    raise SystemExit("expected a native build archive")
backend = tree / "rattle/compiler/backend"
encoder = backend / "codegen/quick/src/encode.rt"
source = encoder.read_text()
needle = """            self.copy_word(width, to, from);
            self.native.emit(Instruction::Imul(rd, Source::Imm(((value & 0xffffffff) as u32).cast_signed())));"""
if source.count(needle) != 1:
    raise SystemExit("review Quick product_by")
source = source.replace(needle, """            if from.scale == DIRECT
                && let Some(rs) = leaf_register(from.base)
                && self.native.scaled_product(width, rd, rs, value)
            {
                return;
            }
""" + needle)
lea = "                self.native.emit(Instruction::Lea(rd, Address { base, offset: from.offset.cast_signed() }));"
if source.count(lea) != 1:
    raise SystemExit("review Quick address_word")
encoder.write_text(source.replace(lea, """                if width == 4 && self.native.offset32(rd, base, from.offset.cast_signed()) {
                    return;
                }
""" + lea))
with (backend / "arm64/assembler/src/assembler.rt").open("a") as out:
    out.write(Path(__file__).with_name("product.rt").read_text())
    out.write(Path(__file__).with_name("offset.rt").read_text())
