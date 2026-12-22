# SPDX-License-Identifier: Apache-2.0
"""Inspect the actual native proof artifact without recompiling the MIR crate."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from parse_all import HERE, declarations, positions, render
sys.path.insert(0, str(HERE.parent / 'M7-execution'))
from coverage_pages import pages_source
sys.path.pop(0)


def sealed_names(obj, module):
    """Require compiled sealed definitions in the intended module."""
    prefix = 'Rattle-mir-specs.' + module
    if (obj['kind'] != 'module' or obj['module'] != prefix or obj['axioms']
            or obj['holes'] or obj['skipped_declarations'] or obj['refused_declarations']):
        raise ValueError(f'incomplete or unexpected AnTT module {prefix}')
    return {item['name'] for item in obj['interface']['globals']
            if item['kind'] == 'def' and not item['axiom'] and not item['private']
            and item['kernel'].get('sealed') == prefix + '.' + item['name']}


def sealed(work, module, checker):
    """Inspect the compiled interface without expanding shared proof terms."""
    prefix = 'Rattle-mir-specs.' + module
    obj = work / 'mir.contracts.cache' / (prefix + '.oantt')
    info = subprocess.check_output([checker, 'print', '--json', '-j', '1', obj])
    return sealed_names(json.loads(info), module)


def check(work, verdict, checker=None):
    data = verdict.read_bytes()
    if (work / 'VPages.antt').read_text() != pages_source(data):
        raise ValueError('staged pages differ from the supplied verdict')
    if (work / 'VParsed.antt').read_text() != render(data):
        raise ValueError('generated parse witnesses differ from the supplied directory')
    names = sealed(work, 'VParsed', checker or os.environ.get('ANTT', 'antt'))
    expected = {f'complete-{p}' for p in positions(data)}
    if {name for name in names if name.startswith('complete-')} != expected:
        raise ValueError('native proof has a different set of function offsets')
    declared = {f'declared-{p}' for p in declarations(data)}
    if {name for name in names if name.startswith('declared-')} != declared:
        raise ValueError('native proof has a different set of declaration offsets')
    required = {'all-declarations', 'decl-frame', 'decl-truncated', 'decl-tag',
                'all-parsed', 'meaning', 'trailing', 'truncated', 'hidden-statement',
                'default-tag', 'extended-zero'}
    if required - names:
        raise ValueError(f'missing native evidence: {sorted(required - names)}')
    print(f'Found {len(expected)} function and {len(declared)} declaration witnesses, '
          'eight parser controls and both aggregate proofs')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work', type=Path, help='native contracts output directory')
    parser.add_argument('verdict', type=Path, help='input verdict MIR')
    args = parser.parse_args()
    check(args.work, args.verdict)


if __name__ == '__main__':
    main()
