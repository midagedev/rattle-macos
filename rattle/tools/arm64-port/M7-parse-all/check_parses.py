# SPDX-License-Identifier: Apache-2.0
"""Inspect the actual native proof artifact without recompiling the MIR crate."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys

from parse_all import HERE, declarations, positions, render
sys.path.insert(0, str(HERE.parent / 'M7-execution'))
from coverage_pages import pages_source
sys.path.pop(0)


def check(work, verdict):
    data = verdict.read_bytes()
    if (work / 'VPages.antt').read_text() != pages_source(data):
        raise ValueError('staged pages differ from the supplied verdict')
    if (work / 'VParsed.antt').read_text() != render(data):
        raise ValueError('generated parse witnesses differ from the supplied directory')
    prefix = 'Rattle-mir-specs.VParsed'
    obj = work / 'mir.contracts.cache' / (prefix + '.oantt')
    result = subprocess.run([os.environ.get('ANTT', 'antt'), 'print', obj], check=True,
                            stdout=subprocess.PIPE, text=True)
    names = set(re.findall(r'^sealed "' + re.escape(prefix) + r'\.([^"]+)"', result.stdout, re.M))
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
