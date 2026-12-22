# SPDX-License-Identifier: Apache-2.0
"""Embed M7-execution's unchanged concrete CPU definitions into the native MIR spec."""
from pathlib import Path
import sys

PORT = Path(__file__).resolve().parents[1]


def excerpt(path, start, end):
    text = (PORT / path).read_text()
    begin = text.index(start)
    return text[begin:text.index(end, begin)]


def trace_symbols(binary):
    sys.path.insert(0, str(PORT / 'M7-symbols'))
    from symbols import symbols
    table = symbols(binary)
    for name in ('app::main.thunk', 'mylib::next.thunk', '_overflow'):
        if name not in table:
            raise ValueError(f'expected unique code symbol {name}')
    return table


def stage_image(work, path):
    from coverage_pages import pages_source
    binary = (path / 'p').read_bytes()
    if binary != (path / 'p.build/prove/p').read_bytes():
        raise ValueError('executable differs from proved driver output')
    (work / 'Image.antt').write_text(pages_source(binary))
    (work / 'Machine.antt').write_text(machine_source())
    symbol_source = (PORT / 'M7-symbols/Symbols.antt').read_text()
    (work / 'Symbols.antt').write_text(symbol_source.replace('Validate.Machine', 'Rattle.mir.specs.Machine'))
    names = (PORT / 'M7-grammar/Names.antt').read_text()
    table = trace_symbols(binary)
    for token, name in [('CALLER_ROW', 'app::main.thunk'), ('CALLEE_ROW', 'mylib::next.thunk'),
                        ('TRAP_ROW', '_overflow')]:
        names = names.replace(token, str(table[name][1]))
    (work / 'Names.antt').write_text(names)


def machine_source():
    layout = '\n\n'.join([
        (PORT / 'M7-layout/Lib.antt').read_text(),
        (PORT / 'M7-layout/Segment.antt').read_text(),
        excerpt('M7-execution/Coverage.antt', 'abbrev pub same :', '-- SHARED DECODERS'),
        excerpt('M7-execution/Coverage.antt', 'abbrev pub page :', 'abbrev pub accepted :'),
        excerpt('M7-execution/Coverage.antt', 'abbrev pub page-sizes :', 'abbrev pub stream :'),
    ])
    template = (PORT / 'M7-grammar/Machine.antt').read_text()
    return template.replace('LAYOUT_MODEL', layout)


def program(path):
    sys.path.insert(0, str(PORT / 'M7-layout'))
    from macho_facts import trace_words
    from checked_layout import PCS
    expected, _ = trace_words(path / 'p', trace_symbols((path / 'p').read_bytes()))
    if tuple(sorted(expected)) != PCS:
        raise ValueError('unexpected execution addresses')
    out = []
    arm = PORT.parents[1] / 'bootstrap/backend-a64/src/A64'
    out.extend([
        excerpt(arm / 'Instructions.antt', 'pub data Condition :', '\n\n'),
        excerpt(arm / 'Encoding.antt', 'abbrev pub condition_code :', '\n\n'),
        excerpt('M7-branches/src/Lib.antt', 'abbrev pub base-test :', 'pub opposite :'),
        excerpt('M7-flags/src/Lib.antt', 'abbrev pub diff :', 'pub flags :').replace('overflow', 'cmp-overflow'),
        excerpt('M7-steps/src/Lib.antt', 'abbrev pub target26 :', '\n\n'),
        excerpt('M7-execution/AddFlags.antt', 'abbrev pub plus-sign :', 'pub add-byte-flag :'),
        excerpt('M7-mir-step/Payload.antt', 'abbrev pub same :', 'pub decoded-add :'),
        excerpt('M7-execution/Run.antt', 'abbrev pub Store :', 'pub agreement :'),
    ])
    sites = ', '.join(f'({pc}, {expected[pc]})' for pc in PCS)
    out.append(f'abbrev pub sites : List (ℕ × ℕ)\nsites = [ {sites} ]')
    return '\n\n'.join(out)


def stage_verdict(path, work):
    """Reuse the paged M7-execution proof, importing the native dependencies."""
    sys.path.insert(0, str(PORT / 'M7-execution'))
    from boundary import Reader
    from coverage_pages import stage as stage_coverage
    from replay_records import stage as stage_replay

    raw = (path / 'p.build/prove/p.mir').read_bytes()
    stage_coverage(work, Reader(raw))
    stage_replay(work, path, raw)
    for module in ('Coverage', 'Replay'):
        source = work / (module + '.antt')
        text = source.read_text()
        for name in ('Format', 'Primitives'):
            text = text.replace('MirStep.' + name, 'Rattle.encoding.specs.' + name)
        for name in ('Parser', 'Shape', 'Shapes', 'Sound'):
            text = text.replace('MirStep.' + name, 'Rattle.mir.specs.Internal.' + name)
        source.write_text(text.replace('MirStep.', 'Rattle.mir.specs.'))

    image = {}
    for line in (path / 'p.build/prove/objects.tsv').read_text().splitlines():
        if line.startswith(('crate\tapp\t', 'crate\tmylib\t', 'crate\tglobal\t')):
            _, crate, directory = line.split('\t')
            key = 'lib' if crate == 'mylib' else crate
            image[key + '-file'] = (path / (crate + '.mir')).read_bytes()
            with (Path(directory) / (crate + '.rto')).open('rb') as obj:
                image[key + '-object'] = obj.readline(64)
    out = [f'abbrev pub {name} : List ℕ\n{name} = [ {", ".join(map(str, data))} ]'
           for name, data in image.items()]
    out.extend([
        excerpt('M7-mir-step/Payload.antt', 'abbrev pub same :', '-- Fixed type tables'),
        excerpt('M7-execution/Wire.antt', 'abbrev pub name-size :', '-- The eighth unit'),
        excerpt('M7-execution/Packed.antt', 'abbrev pub statements-of :', '-- Only the concrete'),
    ])
    checks = [
        (PORT / 'M7-execution/Companions.antt').read_text(),
        excerpt('M7-execution/Envelope.antt', 'abbrev pub hex-version :', '-- Evaluate the two'),
        excerpt('M7-execution/Envelope.antt', 'abbrev pub inventory :', 'abbrev pub verdict-result :'),
    ]
    template = (PORT / 'M7-grammar/Verdict.antt').read_text()
    template = template.replace('COMPANION_CHECKS', '\n\n'.join(checks))
    (work / 'Verdict.antt').write_text(template.replace('VERDICT_INPUTS', '\n\n'.join(out)))
