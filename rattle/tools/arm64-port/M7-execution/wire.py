# SPDX-License-Identifier: Apache-2.0
"""Stage the upstream reference decoder's byte-oriented subset in isolation."""
from pathlib import Path


def stage_wire(src):
    specs = Path(__file__).resolve().parents[3]/"compiler/encoding/specs"
    (src/"Format.antt").write_bytes((specs/"Format.antt").read_bytes())
    primitives = (specs/"Primitives.antt").read_text()
    # The full text decoder depends on the generated core target. Packed
    # names here remain byte strings, without claiming UTF-8 validation.
    start = primitives.index("unfoldable pub text :")
    end = primitives.index("-- An enum is one byte", start)
    primitives = (primitives[:start] + primitives[end:]).replace(
        "from Rattle.core.specs.Text.Str use is_utf8\n", "")
    primitives = primitives.replace("use Bytes, Text", "use Bytes")
    (src/"Primitives.antt").write_text(
        primitives.replace("Rattle.encoding.specs.Format", "MirStep.Format"))
