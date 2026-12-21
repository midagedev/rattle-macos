# SPDX-License-Identifier: Apache-2.0
"""Exercise one live incremental driver session per fixture."""
from pathlib import Path
import subprocess
import sys
import tempfile


def fixture(size, edit):
    return ''.join(f'pub fn f{i}(x: u64) -> u64 {{ x ^ {i + int(i == edit)} }}\n'
                   for i in range(size))


def verify(text, size):
    revisions = []
    for line in text.splitlines():
        if line in ('revision true', 'revision false'):
            if (line == 'revision false') != (len(revisions) == 1):
                raise ValueError('unexpected driver edit flag')
            revisions.append([])
        elif line.startswith('mir ') and revisions:
            revisions[-1].append(tuple(line.split()[1:]))
        else:
            raise ValueError(f'unexpected trace line {line!r}')
    cold, history, comment, changed, restored = revisions
    expected = sorted(f'sample::f{i}' for i in range(size))
    if sorted(name for group in cold for name in group) != expected:
        raise ValueError('missing or duplicate cold functions')
    if history != cold:
        raise ValueError('unchanged revision lost prior query history')
    if comment:
        raise ValueError('comment edit triggered MIR')
    target = f'sample::f{size//2}'
    owning = [group for group in cold if target in group]
    if changed != owning or restored != owning:
        raise ValueError(f'expected only {owning}, got {changed} and {restored}')
    if size < 256 and len(cold) != size:
        raise ValueError('expected singleton batches')
    if size >= 1024 and not 1 < len(owning[0]) < size:
        raise ValueError('fixture no longer exercises a multi-function batch')
    return [(len(groups), sum(map(len, groups))) for groups in (cold, comment, changed, restored)], owning[0]


def check(probe, core):
    for size in (64, 1024):
        with tempfile.TemporaryDirectory() as tmp:
            before = Path(tmp)/'before.rt'
            comment = Path(tmp)/'comment.rt'
            after = Path(tmp)/'after.rt'
            before.write_text(fixture(size, None))
            note = '// documentation\n'
            comment.write_text(fixture(size, None) + note)
            after.write_text(fixture(size, size//2) + note)
            trace = subprocess.check_output([probe, core, before, comment, after], text=True)
            counts, owners = verify(trace, size)
            print(size, 'MIR batches/functions cold, comment, edited, restored', counts, owners)


if __name__ == '__main__':
    check(*(Path(p).resolve() for p in sys.argv[1:]))
