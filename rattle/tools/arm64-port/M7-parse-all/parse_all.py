# SPDX-License-Identifier: Apache-2.0
"""Produce a native grammar proof for all function and declaration frames in a verdict."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'M7-mir-step'))
from boundary import Reader
sys.path.pop(0)

GRAMMARS = ('function generics ty int_ty format entry place operand term statement projection '
            'generic_arg function_ref rvalue mask vector_op abort_kind arm binary_op mode '
            'unary_op rounding wide_op bulk_op ordering intrinsic')
DECL_GRAMMARS = 'declaration type_definition repr impl impl_constant method thread_local static constant'
PARSERS = 'one_of byte return ◌>>=◌ u32 u64 u128 take_bytes list items raw counted_bytes four_bytes option pair'


def _positions(data, selected):
    reader = Reader(data)
    reader.take(12)
    for _ in range(reader.count()):
        for kind in ('function', 'declaration'):
            for _ in range(reader.count()):
                if kind == selected:
                    yield reader.pos
                reader.take(8)
                reader.take(reader.count())
                reader.take(reader.number(4))


def positions(data):
    return _positions(data, 'function')


def declarations(data):
    return _positions(data, 'declaration')


def _proof(names):
    proof = 'tt'
    for witness in reversed(names):
        proof = f'({witness},\n    {proof})'
    return proof


def render(data):
    text = (HERE / 'Parsed.antt').read_text()
    text = text.replace('DECL_GRAMMARS', ', '.join(DECL_GRAMMARS.split()))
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
    text += f"""
pub all-parsed : (complete groups ≡ true) × Every (positions groups)
all-parsed = (verified-index, {_proof(witnesses)})
"""
    unfold = f'unfolding {DECL_GRAMMARS} generics term ty int_ty format signed {PARSERS}'
    text += '\n' + (HERE / 'Declarations.antt').read_text().replace('UNFOLD', unfold)
    declared = []
    for pos in declarations(data):
        text += f"""
pub declared-{pos} : Declared (body {pos})
{unfold}
declared-{pos} = (refl, refl, λ rest. refl)
"""
        declared.append(f'declared-{pos}')
    return text + f"""
pub all-declarations : (complete groups ≡ true) × AllDeclarations (declarations groups)
all-declarations = (verified-index, {_proof(declared)})
"""
