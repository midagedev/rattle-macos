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
            revisions[-1].append(tuple(line.split()[2:]))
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


def dependency_sources():
    def source(param, literal, argument):
        return (f'pub fn callee(x: {param}) -> u64 {{ (x as u64) ^ {literal} }}\n'
                f'pub fn caller(x: {argument}) -> u64 {{ callee(x) }}\n'
                'pub fn other(x: u64) -> u64 { x ^ 9 }\n')

    return [source('u64', 1, 'u64'), source('u64', 2, 'u64'), source('u32', 2, 'u64'),
            source('u32', 2, 'u32'), source('u64', 1, 'u64')]


def traces(probe, core):
    with tempfile.TemporaryDirectory() as tmp:
        cmd = [probe, core]
        for size in (64, 1024):
            before = Path(tmp)/f'{size}-before.rt'
            comment = Path(tmp)/f'{size}-comment.rt'
            after = Path(tmp)/f'{size}-after.rt'
            before.write_text(fixture(size, None))
            note = '// documentation\n'
            comment.write_text(fixture(size, None) + note)
            after.write_text(fixture(size, size//2) + note)
            cmd.extend([before, before, comment, after, before, '--'])
        for i, text in enumerate(dependency_sources()):
            path = Path(tmp)/f'dep-{i}.rt'
            path.write_text(text)
            cmd.append(path)
        return subprocess.check_output(cmd, text=True).split('next\n')


def verify_dependencies(text):
    revisions = []
    for line in text.splitlines():
        if line == 'revision true':
            revisions.append(({}, []))
        elif line.startswith('mir ') and revisions:
            _, key, *names = line.split()
            batch = revisions[-1][0]
            if not key.isdecimal() or key in batch:
                raise ValueError(f'bad batch key {key}')
            batch[key] = names
        elif line.startswith('error ') and revisions:
            _, start, message = line.split(' ', 2)
            revisions[-1][1].append((int(start), message))
        else:
            raise ValueError(f'unexpected dependency trace {line!r}')
    cold, body, invalid, fixed, restored = revisions
    owners = {names[0]: key for key, names in cold[0].items() if len(names) == 1}
    if len(cold[0]) != 3 or set(owners) != {'sample::callee', 'sample::caller', 'sample::other'}:
        raise ValueError('expected three singleton MIR batches')
    callee = owners['sample::callee']
    caller = owners['sample::caller']
    argument = dependency_sources()[2].index('callee(x)') + len('callee(')
    expected = [(argument, 'Types("expected `u32`, found `u64`")')]
    if invalid[1] != expected:
        raise ValueError(f'missing type error at stale caller argument {invalid[1]}')
    if any(errors for _, errors in [cold, body, fixed, restored]):
        raise ValueError('unexpected failure of a valid dependency fixture')
    target = {callee: cold[0][callee]}
    user = {caller: cold[0][caller]}
    # The failed caller query still ran, but it must yield no function.
    if body[0] != target or invalid[0] != {**target, caller: []}:
        raise ValueError('incorrect callee body or signature invalidation')
    if fixed[0] != user or restored[0] != {**target, **user}:
        raise ValueError('incorrect caller recovery or restore')


def check(probe, core):
    small, large, dependency = traces(probe, core)
    for size, trace in [(64, small), (1024, large)]:
        counts, owners = verify(trace, size)
        print(size, 'MIR batches/functions cold, comment, edited, restored', counts, owners)
    verify_dependencies(dependency)
    print('Callee body, stale caller rejection, repair and restore passed. Unrelated batch reused.')


if __name__ == '__main__':
    check(*(Path(p).resolve() for p in sys.argv[1:]))
