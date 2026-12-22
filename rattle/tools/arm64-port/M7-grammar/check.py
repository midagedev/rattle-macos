# SPDX-License-Identifier: Apache-2.0
"""Check upstream MIR contracts with Rattle's generated types on Apple Silicon."""
import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[2]
COMPILER = SRC / 'compiler'


def logic(cache, work):
    checked = work / 'checked'
    hashes = work / 'logic.hashes'
    args = ['--logic-hashes', hashes]
    sets = [line.split() for line in (cache / 'sets').read_text().splitlines()]
    cached_count = len(sets)
    front = (COMPILER / 'BUILD.bazel').read_text().split('name = "front_logic",')[1].split('},')[0]
    sets.extend((name, folder) for folder, name in re.findall(r'"//(compiler/[^"]+)": "([^"]+)"', front))
    lines = []
    for name, folder in sets:
        root = (cache / 'call-table' if folder == '@table' else SRC / folder) / 'src'
        files = sorted(root.rglob('*.antt'), key=str)
        if not files:
            raise ValueError(root)
        blob = b''.join(p.read_bytes() + b'\0' for p in files)
        digest = hashlib.sha256(len(blob).to_bytes(8, 'little') + blob).hexdigest()
        lines.append(' '.join([name, digest, *(str(p.relative_to(root)) for p in files)]) + '\n')
        args += ['--logic', f'{name}={root}']
    if not cached_count or ''.join(lines[:cached_count]) != (cache / 'logic.hashes').read_text():
        raise ValueError('logic inputs differ from cache')
    hashes.write_text(''.join(lines))
    shutil.copytree(cache / 'checked', checked)
    return args


def probe(path):
    sys.path.insert(0, str(HERE.parent / 'M7-mir-step'))
    text = (HERE / 'Probe.antt').read_text()
    if path:
        from boundary import verify
        from execution_source import program
        # Keep the independent replay check, discard its record selections.
        verify(path / 'mylib.mir', path / 'p.build/prove/p.mir')
        imports = 'from Rattle.mir.specs.Verdict use caller, callee\n'
        imports += 'from Rattle.mir.specs.Certified use backed-selection as selected, backed-bodies as selected-bodies\n'
        imports += 'from Rattle.mir.specs.Machine use child, parent, overflow, checked, image-ok, valid-image\n'
        imports += 'from Rattle.mir.specs.Names use NamedSites, named-sites\n'
        text = imports + text[:text.index('abbrev pub caller :')] + text[text.index('abbrev pub body-of :'):]
        return text.replace('EXECUTION', program(path)) + '\n' + (HERE / 'Join.antt').read_text()
    from test_boundary import APP, LIB
    for key, payload in [('CALLER', APP[22:]), ('CALLEE', LIB[24:])]:
        text = text.replace(key + '_BYTES', '[ ' + ', '.join(map(str, payload)) + ' ]')
    return text.split('EXECUTION')[0]


def stage_modules(path, work, root, args):
    modules = ''
    if path:
        from execution_source import stage_image, stage_verdict
        import source_records
        stage_verdict(path, work)
        stage_image(work, path)
        source_records.stage(path, work)
        for name in ('Pages', 'Coverage', 'Replay', 'Verdict', 'Image', 'Machine', 'Symbols', 'Names', *source_records.modules()):
            args.extend(['--antt', f'{name}.antt={work}/{name}.antt'])
            modules += f'pub mod {name}\n'
    (work / 'Lib.antt').write_text(root.read_text() + '\n' + modules + 'pub mod Probe\n')
    args.extend(['--antt', f'Probe.antt={work}/Probe.antt'])


def symbol_changes(work):
    # Change n_value in each nlist_64 without changing the text bytes or expected trace.
    for start, value, proof in [(66, 0x100004070, 'caller-site'), (14, 0x100004010, 'callee-site'),
                                (109, 0x1000041A0, 'trap-site')]:
        def row(pc):
            data = start.to_bytes(4, 'little') + bytes([14, 1, 0, 0]) + pc.to_bytes(8, 'little')
            return ', '.join(map(str, data))
        yield work / 'Image.antt', row(value), row(value + 4), (proof + ' =', 'Names.antt:')


def reject_changes(work, command):
    probe_file = work / 'Probe.antt'
    envelope = work / 'Verdict.antt'
    cases = [(probe_file, 'IntTy.U8) 41', 'IntTy.U8) 42',
              ('call = refl', '`42` (expected)', '`41` (found)'))]
    if envelope.exists():
        import source_records
        cases.extend(symbol_changes(work))
        cases.extend(source_records.negative_cases(work))
        cases.extend([
            (envelope, 'lease-position = length envelope + 2',
             'lease-position = length envelope + 3', ('lease-aligned =',)),
            (work / 'Replay.antt', 'equal-records (from-groups fn10) heap-functions',
             'equal-records (from-groups fn10) heap-declarations', ('replayed-all =',)),
            (envelope, 'some (x, y)', 'some (y, x)', ('selected-bodies =',)),
            # Mutate the original image bytes. Do not change the expected words.
            (work / 'Image.antt', '5, 0, 0, 0, 5, 0, 0, 0, 6, 0, 0, 0',
             '5, 0, 0, 0, 1, 0, 0, 0, 6, 0, 0, 0', ('valid-image =', 'Machine.antt:')),
            (work / 'Image.antt', '0, 0, 0, 0, 0, 64, 0, 0, 14, 0, 0, 0',
             '0, 0, 0, 0, 0, 128, 0, 0, 14, 0, 0, 0', ('mapped =', 'Machine.antt:')),
            (work / 'Image.antt', '223, 0, 0, 145, 32, 5, 128, 210',
             '223, 0, 0, 145, 64, 5, 128, 210',
             ('typed-agreement =', 'Probe.antt:', 'checked-sites =', '`43` (expected)', '`42` (found)')),
        ])
    else:
        cases.append((probe_file, '3, 31, 0, 0, 0, 4', '3, 30, 0, 0, 0, 4',
                      ('boundaries =', '(function.run caller).1 ≡ []', 'length (body-of caller).bytes ≡ 31')))
    for source, old, new, expected in cases:
        original = source.read_text()
        try:
            if source.name == 'Image.antt' and original.count(old) != 1:
                raise ValueError('ambiguous executable mutation')
            if not any(part.endswith('.antt:') for part in expected):
                expected = (*expected, source.name + ':')
            changed = original.replace(old, new, 1)
            if changed == original:
                raise ValueError(f'missing mutation target {old}')
            source.write_text(changed)
            result = subprocess.run(command, cwd=work, text=True, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT)
            if result.returncode <= 0 or not all(part in result.stdout for part in expected):
                raise RuntimeError('missing the expected proof failure\n' + result.stdout)
            print('Rejected mutation in', expected[0].split()[0], flush=True)
        finally:
            source.write_text(original)


DEPENDENCIES = ('lemmas/std', 'lemmas/goals', 'limits', 'base/stack', 'base', 'encoding')


def library(rel):
    folder = COMPILER / rel
    rule = (folder / 'BUILD.bazel').read_text().split('rattle_library(')[1].split(')')[0]
    name = re.search(r'name = "([^"]+)"', rule)[1]
    deps = ['core'] + [re.split('[:/]', dep)[-1] for dep in re.findall(r'"//([^"]+)"', rule.split('deps =')[1])]
    return folder, name, deps


def run_contracts(a, stage, reject, cache=None):
    """Extend only the MIR spec in a fresh working directory, leaving compiler sources intact."""
    work = a.work

    def run(mode, name, out, *args):
        print(mode, name, flush=True)
        result = subprocess.run([a.compiler, mode, '--crate-name', name, '--threads', '1',
                                 '--output', out, *args], cwd=work)
        if result.returncode:
            raise SystemExit(result.returncode)

    flags = logic(a.logic, work)
    words = (a.std / 'std.object.words').read_text().splitlines()
    libraries = {Path(p).stem: Path(p).parent
                 for flag, p in zip(words, words[1:]) if flag == '--interface'}
    libraries['std'] = a.std
    roots = dict(libraries)
    rules = [library(rel) for rel in DEPENDENCIES]
    reused = cache is not None and cache.restore(a, libraries, COMPILER, rules)
    if not reused:
        run('logic', 'core', work / 'checked', '--library-crates', 'core', *flags)
    for folder, name, deps in (*rules, library('mir')):
        if name != 'mir' and reused:
            roots[name] = work
            continue
        if name == 'mir' and not reused and cache is not None:
            cache.publish(a)
        args = ['--target', 'aarch64-macos']
        for dep in deps:
            args.extend(['--interface', roots[dep] / f'{dep}.interface',
                         '--codegen-interface', roots[dep] / f'{dep}.rtc'])
        src = folder / 'src/lib.rt'
        run('interface', name, work / f'{name}.interface', *args,
            '--codegen-output', work / f'{name}.rtc', src)
        args += [*flags, '--checked-logic', work / 'checked', '--library-crates', ','.join(libraries)]
        for dep in dict.fromkeys([*libraries, *deps]):
            args.extend(['--contracts', roots[dep] / f'{dep}.contracts'])
        for sub, prefix in [('specs', ''), ('lemmas', 'Lemmas/'), ('proofs', '../proofs/')]:
            for path in sorted((folder / sub).rglob('*.antt')):
                key = str(path.relative_to(folder / sub))
                if sub != 'proofs' or key == 'Impls.antt' or key.startswith('Impls/'):
                    if name == 'mir' and key == 'Lib.antt' and sub == 'specs':
                        stage(a.artifacts, work, path, args)
                        path = work / 'Lib.antt'
                    args.extend(['--antt', f'{prefix}{key}={path}'])
        run('contracts', name, work / f'{name}.contracts', *args, src)
        if name == 'mir' and a.mutation:
            reject(work, [a.compiler, 'contracts', '--crate-name', name,
                                  '--threads', '1', '--output', work / 'wrong.contracts',
                                  *args, src])
        roots[name] = work


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('compiler', 'logic', 'std', 'work'):
        parser.add_argument('--' + name, required=True, type=lambda p: Path(p).resolve())
    parser.add_argument('--artifacts', type=Path)
    parser.add_argument('--mutation', action='store_true', help='also reject incorrect proof inputs')
    a = parser.parse_args()
    work = a.work
    # Never trust the presence of old outputs, or write into an input cache.
    work.mkdir()
    (work / 'Probe.antt').write_text(probe(a.artifacts))

    run_contracts(a, stage_modules, reject_changes)
    modules = ['types', 'specs.Internal.Grammar', 'specs.Probe']
    if a.artifacts:
        import source_records
        modules.extend('specs.' + name for name in source_records.modules())
        modules.extend(['specs.Pages', 'specs.Coverage', 'specs.Replay', 'specs.Verdict', 'specs.Image', 'specs.Machine',
                        'specs.Symbols', 'specs.Names'])
    for module in modules:
        path = work / 'mir.contracts.cache' / f'Rattle-mir-{module}.oantt'
        if path.stat().st_size == 0:
            raise ValueError(path)
    print('Checked native MIR Grammar on the caller and callee statements')
    if a.artifacts:
        print('Checked all nine replay files and matched typed operands to the 30-step execution')


if __name__ == '__main__':
    main()
