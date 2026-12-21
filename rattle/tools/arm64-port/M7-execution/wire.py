# SPDX-License-Identifier: Apache-2.0
"""Stage upstream reference decoders in the isolated execution project."""
from pathlib import Path


def stage_wire(src):
    tree = Path(__file__).resolve().parents[3]
    specs = tree/"compiler/encoding/specs"
    # Extract the target-independent UTF-8 recognizer. The other declarations
    # in Str depend on the generated target and core iterator specifications.
    string = (tree/"library/core/specs/Text/Str.antt").read_text()
    utf8 = """from Prim.Native.Nat use ℕ, ◌-◌
from native.Bool use eqb, leb, ltb
from std.List use List, [], ◌∷◌
from std.Bool use Bool, cond, ◌&&◌, ◌||◌
"""
    (src/"Utf8.antt").write_text(string[:string.index("-- What every text")] + utf8 +
                                 string[string.index("abbrev pub following :"):])
    (src/"Format.antt").write_bytes((specs/"Format.antt").read_bytes())
    primitives = (specs/"Primitives.antt").read_text()
    (src/"Primitives.antt").write_text(
        primitives.replace("Rattle.encoding.specs.Format", "MirStep.Format")
                  .replace("Rattle.core.specs.Text.Str", "MirStep.Utf8"))
    for name in ("Parser", "Shape", "Shapes", "Sound"):
        module = (tree/"compiler/mir/specs/Internal"/(name+".antt")).read_text()
        (src/(name+".antt")).write_text(
            module.replace("Rattle.mir.specs.Internal.", "MirStep.")
                  .replace("Rattle.encoding.specs.", "MirStep."))
