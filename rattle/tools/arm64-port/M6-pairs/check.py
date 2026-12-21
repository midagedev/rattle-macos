# SPDX-License-Identifier: Apache-2.0
"""Exercise checked spill pairing on a private copy of the native pass."""
import shutil
from pathlib import Path
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
BUILD = HERE.parents[1]/'rattle-mac/build.sh'


def run(root, module='pairs', main=HERE/'main.rt'):
    source = root/'probe/main.rt'
    source.parent.mkdir()
    shutil.copyfile(main, source)
    shutil.copyfile(HERE.parent/'M6-native'/f'{module}.rt', source.parent/f'{module}.rt')
    if module != "pairs":
        shutil.copyfile(HERE.parent/"M6-native/pairs.rt", source.parent/"pairs.rt")
    crates = root/'probe.crates'
    o3 = HERE.parent/'M6-o3'
    rows = []
    for row in (o3/'crates').read_text().splitlines():
        name, path, *deps = row.split()
        if name in {'arm64_encode', 'object', 'base', 'encoding', 'limits', 'pool'}:
            rows.append(' '.join([name, str((o3/path).resolve()), *deps]))
    rows.append(f'probe {source} core std object arm64_encode')
    crates.write_text('\n'.join(rows) + '\n')
    exe = root/'probe-native'
    subprocess.run(['bash', BUILD, crates, '-o', exe], check=True)
    return subprocess.check_output([exe], text=True)


def oracle_run(root, trace):
    words = list(map(int, trace.splitlines()))
    if words != [0xa93e03a1, 0xaa0103e6, 0xd503201f, 0xd503201f]:
        raise ValueError('unexpected replacement')
    template = (HERE/'frame.S').read_text()
    sequences = {
        'original': 'mov x6,x0\n stur x6,[x29,#-24]\n mov x6,x1\n stur x6,[x29,#-32]',
        'paired': words,
        'swapped': [0xa93e07a0, *words[1:]],
        'stale': [words[0], 0xaa0003e6, *words[2:]],
    }
    asm = root/'spills.s'
    code = []
    for name, sequence in sequences.items():
        if isinstance(sequence, list):
            sequence = '\n'.join(f'.long {w:#x}' for w in sequence)
        code.append(template.replace('ENTRY', '_'+name).replace('SPILLS', sequence))
    asm.write_text('\n'.join(code))
    oracle = root/'oracle'
    subprocess.run(['cc', '-arch', 'arm64', '-Wall', '-Werror', asm, HERE/'oracle.c',
                    '-o', oracle], check=True)
    subprocess.run([oracle], check=True)
    print('25 native register pairs, both stack sentinels, flags and two mutants passed')
    print('Checked both entry sizes and negative controls')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        oracle_run(Path(tmp), run(Path(tmp)))
