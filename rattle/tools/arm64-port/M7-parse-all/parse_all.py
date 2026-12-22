# SPDX-License-Identifier: Apache-2.0
"""Produce a native grammar proof for every function in a verdict."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'M7-mir-step'))
from boundary import Reader
sys.path.pop(0)

GRAMMARS = ('function generics ty int_ty format entry place operand term statement projection '
            'generic_arg function_ref rvalue mask vector_op abort_kind arm binary_op mode '
            'unary_op rounding wide_op bulk_op ordering intrinsic')
PARSERS = 'one_of byte return ◌>>=◌ u32 u64 u128 take_bytes list items raw counted_bytes four_bytes option pair'


def positions(data):
    reader = Reader(data)
    reader.take(12)
    for _ in range(reader.count()):
        for kind in ('function', 'declaration'):
            for _ in range(reader.count()):
                if kind == 'function':
                    yield reader.pos
                reader.take(8)
                reader.take(reader.count())
                reader.take(reader.number(4))


def render(data):
    text = (HERE / 'Parsed.antt').read_text()
    text = text.replace('GRAMMARS', ', '.join(GRAMMARS.split()))
    text = text.replace('PARSERS', ', '.join(PARSERS.split()))
    controls = (HERE / 'Controls.antt').read_text()
    text += '\n' + controls.replace('UNFOLD', f'unfolding {GRAMMARS} {PARSERS}')
    witnesses = []
    for pos in positions(data):
        text += f"""
pub complete-{pos} : Whole (body {pos}) × Lists (body {pos})
unfolding {GRAMMARS} {PARSERS}
complete-{pos} = ((refl, λ rest. refl),
    (record {{ ends = λ rest. refl }}, record {{ ends = λ rest. refl }},
     record {{ ends = λ rest. refl }}, record {{ ends = λ rest. refl }}))
"""
        witnesses.append(f'complete-{pos}')
    proof = 'tt'
    for witness in reversed(witnesses):
        proof = f'({witness},\n    {proof})'
    return text + f"""
pub all-parsed : (complete groups ≡ true) × Every (positions groups)
all-parsed = (verified-index, {proof})
"""
