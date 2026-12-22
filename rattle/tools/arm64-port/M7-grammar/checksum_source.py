# SPDX-License-Identifier: Apache-2.0
"""Stage the verdict checksum for the standalone AnTT validator."""
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
ENCODING = HERE.parents[2] / 'compiler/encoding'


def validator_source():
    """Generate Validate.Integrity, using the same algorithm as native contracts."""
    spec = (ENCODING / 'specs/Checksum.antt').read_text()
    code = (ENCODING / 'src/checksum.rt').read_text()
    # Standalone AnTT has no generated Rattle.encoding.types. Read the actual
    # u64 literals in place of the single import of those two constants.
    constants = []
    for name in ('FOR_WORD', 'FOR_STATE'):
        token, = re.findall(rf'^const {name}: u64 = (0x[0-9a-fA-F_]+);$', code, re.M)
        constants.append(f'abbrev pub {name} : ℕ\n{name} = {int(token.replace("_", ""), 16)}')
    start = spec.index('from Rattle.encoding.specs.TheConstants use')
    end = spec.index('from RattleLemmas.Digits use', start)
    spec = spec[:start] + spec[end:]
    imports, defs = spec.split('unfoldable pub mix :', 1)
    adapter = (HERE / 'FileIntegrity.antt').read_text()
    adapter = adapter[adapter.index('-- Position and number'):adapter.index('abbrev pub raw-ok :')]
    return imports + """from Prim.Native.Nat use ◌-◌, ◌%◌
from native.Bool use eqb, leb, ltb
from std.Bool use Bool, true, cond, ◌&&◌
from std.List use List, [], ◌∷◌
from native.List use get_or, drop, take
from std.Path use ap, ◌∙◌, ◌≡◌, refl
from Validate.Directory use file-size, slice, page

""" + '\n\n'.join(constants) + """

abbrev pub seed : ℕ
seed = FOR_STATE

unfoldable pub mix :""" + defs + '\n' + adapter + """
abbrev pub verdict-read : Read
verdict-read pos size = read_le w64 (slice pos size) 0

-- Directory checks the 26-byte empty-hints trailer and final u64.
-- The nested one-byte payload begins 25 bytes before the end.
abbrev pub checksums : Bool
checksums = verified verdict-read 0 (file-size - 8) &&
    verified verdict-read (file-size - 25) 1

abbrev pub reads : Bool
reads = pages-ok verdict-read page (file-size - 8) (file-size - 25)

pub pages-agree : reads ≡ true
pages-agree = refl

abbrev pub checksum-ok : Bool
checksum-ok = checksums && reads

pub verified-sum : checksum-ok ≡ true
unfolding mix
verified-sum =
    let checked : checksums ≡ true = refl in
    ap (λ v. v && reads) checked ∙ pages-agree
"""
