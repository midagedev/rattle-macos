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
    if not ''.join(lines).startswith((cache / 'logic.hashes').read_text()):
        raise ValueError('logic inputs differ from cache')
    hashes.write_text(''.join(lines))
    shutil.copytree(cache / 'checked', checked)
    return args


def probe(path):
    sys.path.insert(0, str(HERE.parent / 'M7-mir-step'))
    if path:
        from boundary import verify
        caller, callee = verify(path / 'mylib.mir', path / 'p.build/prove/p.mir')
    else:
        from test_boundary import APP, LIB
        caller, callee = APP[22:], LIB[24:]
    text = (HERE / 'Probe.antt').read_text()
    for key, payload, size in [('CALLER', caller, 31), ('CALLEE', callee, 23)]:
        prefix = bytes([3]) + size.to_bytes(4, 'little')
        if payload[-size-5:-size] != prefix:
            raise ValueError(f'unexpected {key} statement list')
        text = text.replace(key + '_BYTES', '[ ' + ', '.join(map(str, payload[-size:])) + ' ]')
    return text


def reject_wrong_argument(work, command):
    original = (work / 'Probe.antt').read_text()
    wrong = original.replace('IntTy.U8) 41', 'IntTy.U8) 42')
    if original == wrong:
        raise ValueError('missing literal in statement proof')
    try:
        (work / 'Probe.antt').write_text(wrong)
        result = subprocess.run(command, cwd=work, text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT)
    finally:
        (work / 'Probe.antt').write_text(original)
    expected = ('Probe.antt:', 'call = refl', '`42` (expected)', '`41` (found)')
    if result.returncode <= 0 or not all(part in result.stdout for part in expected):
        raise RuntimeError('missing the expected literal mismatch\n' + result.stdout)
    print('Rejected a false claim that the caller passes 42')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('compiler', 'logic', 'std', 'work'):
        parser.add_argument('--' + name, required=True, type=lambda p: Path(p).resolve())
    parser.add_argument('--artifacts', type=Path)
    parser.add_argument('--mutation', action='store_true', help='also check a wrong typed literal')
    a = parser.parse_args()
    work = a.work
    # Never trust the presence of old outputs, or write into an input cache.
    work.mkdir()
    (work / 'Probe.antt').write_text(probe(a.artifacts))

    def run(mode, name, out, *args):
        print(mode, name, flush=True)
        result = subprocess.run([a.compiler, mode, '--crate-name', name, '--threads', '1',
                                 '--output', out, *args], cwd=work)
        if result.returncode:
            raise SystemExit(result.returncode)

    flags = logic(a.logic, work)
    run('logic', 'core', work / 'checked', '--library-crates', 'core', *flags)
    words = (a.std / 'std.object.words').read_text().splitlines()
    libraries = {Path(p).stem: Path(p).parent
                 for flag, p in zip(words, words[1:]) if flag == '--interface'}
    libraries['std'] = a.std
    roots = dict(libraries)
    for rel in ('lemmas/std', 'lemmas/goals', 'limits', 'base/stack', 'base', 'encoding', 'mir'):
        folder = COMPILER / rel
        rule = (folder / 'BUILD.bazel').read_text().split('rattle_library(')[1].split(')')[0]
        name = re.search(r'name = "([^"]+)"', rule)[1]
        deps = ['core'] + [re.split('[:/]', dep)[-1] for dep in re.findall(r'"//([^"]+)"', rule.split('deps =')[1])]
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
                        root = work / 'Lib.antt'
                        root.write_text(path.read_text() + '\npub mod Probe\n')
                        path = root
                        args.extend(['--antt', f'Probe.antt={work}/Probe.antt'])
                    args.extend(['--antt', f'{prefix}{key}={path}'])
        run('contracts', name, work / f'{name}.contracts', *args, src)
        if name == 'mir' and a.mutation:
            reject_wrong_argument(work, [a.compiler, 'contracts', '--crate-name', name,
                                         '--threads', '1', '--output', work / 'wrong.contracts',
                                         *args, src])
        roots[name] = work
    for module in ('types', 'specs.Internal.Grammar', 'specs.Probe'):
        path = work / 'mir.contracts.cache' / f'Rattle-mir-{module}.oantt'
        if path.stat().st_size == 0:
            raise ValueError(path)
    print('Checked native MIR Grammar on the caller and callee statements')


if __name__ == '__main__':
    main()
