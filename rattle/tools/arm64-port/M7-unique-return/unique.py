# SPDX-License-Identifier: Apache-2.0
"""Stage the return-value proof modules inside a private native MIR project."""
from pathlib import Path

HERE = Path(__file__).resolve().parent


def modules(imports, twice=False, pair=False):
    result = {}
    names = ['Invariant', 'Initial', 'Results', 'One']
    if pair:
        names.append("Pair")
    if twice:
        names.append('Twice')
    for name in names:
        source = (HERE / f'src/{name}.antt').read_text()
        source = source.replace('from A64UniqueReturn.', 'from Rattle.mir.specs.VUnique')
        source = source.replace('from A64TwoCalls use', 'from Rattle.mir.specs.VTwoCalls use')
        result['VUnique' + name] = imports(source)
    return result
