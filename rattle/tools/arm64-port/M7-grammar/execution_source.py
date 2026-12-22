# SPDX-License-Identifier: Apache-2.0
"""Embed M7-execution's unchanged concrete CPU definitions into the native MIR spec."""
from pathlib import Path
import re
import subprocess
import sys

PORT = Path(__file__).resolve().parents[1]


def excerpt(path, start, end):
    text = (PORT / path).read_text()
    begin = text.index(start)
    return text[begin:text.index(end, begin)]


def program(path):
    sys.path[:0] = [str(PORT / p) for p in ('M7-layout', 'M7-writes')]
    from macho_facts import trace_words
    from measure import section
    exe = path / 'p'
    expected, _ = trace_words(exe)
    text = section(exe.read_bytes())
    layout = subprocess.check_output(['otool', '-l', exe], text=True)
    base = int(re.search(r'sectname __text\s+segname __TEXT\s+addr (0x\w+)', layout)[1], 16)
    out = []
    for name, pc, size in [('child', 0x100004010, 68), ('parent', 0x100004070, 60),
                           ('overflow', 0x1000041A0, 4)]:
        data = text[pc-base:pc-base+size]
        if pc < base or data != b''.join(expected[p].to_bytes(4, 'little') for p in range(pc, pc+size, 4)):
            raise ValueError(f'changed machine code at {pc:#x}')
        out.append(f'abbrev pub {name} : Bytes\n{name} = [ {", ".join(map(str, data))} ]')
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
