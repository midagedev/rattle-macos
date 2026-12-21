# SPDX-License-Identifier: Apache-2.0
"""Bind the V16 population-count theorem to clang and optional M6-native symbols."""
import argparse
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'M7-writes'))
from measure import section


def witness(label, width, n, d, words):
    args = ' '.join(map(str, [width, n, d, *words]))
    return (f'\npub {label} : Site {args}\n'
            f'{label} = certify {args} refl omega omega omega refl refl refl refl refl refl\n')


def probes(root):
    lines = ['.text']
    params = [(w, n, d) for w in (32, 64) for n in range(16) for d in range(16)]
    for width, n, d in params:
        lines.extend([f'fmov s16,w{n}' if width == 32 else f'fmov d16,x{n}',
                      'cnt v16.8b,v16.8b', 'addv b16,v16.8b', f'fmov x{d},d16'])
    obj = root/'instructions.o'
    subprocess.run(['clang', '-arch', 'arm64', '-x', 'assembler', '-c', '-', '-o', obj],
                   input='\n'.join(lines)+'\n', text=True, check=True)
    words = struct.iter_unpack('<4I', section(obj.read_bytes()))
    return dict(zip(params, words, strict=True))


def artifact(obj):
    symbols = subprocess.check_output(['nm', '-n', obj], text=True)
    code = bytes(section(obj.read_bytes()))
    for width, name in [(32, 'pop32'), (64, 'pop64'), (32, 'pop_signed')]:
        offsets = re.findall(r'^([0-9a-fA-F]+) [Tt] app::' + name + '$', symbols, re.M)
        start, = [int(a, 16) for a in offsets if code.startswith(bytes.fromhex('fd7bbfa9'), int(a, 16))]
        words = []
        for off in range(start, start+512, 4):
            word, = struct.unpack_from('<I', code, off)
            if word == 0xd65f03c0:
                break
            words.append(word)
        else:
            raise ValueError(f'missing RET for {name}')
        i, = [i for i, w in enumerate(words) if w >> 10 == 0x0e205800 >> 10]
        if i < 1 or i+2 >= len(words):
            raise ValueError(f'incomplete sequence for {name}')
        seq = words[i-1:i+3]
        print(name, *map(hex, seq))
        yield witness('linked-'+name, width, 0, 1, seq)


def run(obj):
    project = json.loads((HERE/'antt-project.json').read_text())
    project['mounts'] = {k: str((HERE/v).resolve()) for k, v in project['mounts'].items()}
    model = (HERE/'src/Pop.antt').read_text()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'antt-project.json').write_text(json.dumps(project))
        (root/'src').mkdir()
        cases = probes(root)
        positive = ''.join(witness(f'native-{w}-{n}-{d}', w, n, d, seq)
                           for (w, n, d), seq in cases.items())
        if obj:
            positive += ''.join(artifact(obj))
        bad = {}
        for width in (32, 64):
            for i, mask in [(0, 1), (0, 32), (0, 0x80400000), (1, 32), (1, 1 << 30),
                            (2, 1), (2, 32), (3, 32), (3, 1)]:
                seq = list(cases[width, 0, 1])
                seq[i] ^= mask
                label = f'bad-{width}-{i}-{mask}'
                bad[label] = witness(label, width, 0, 1, seq)
        for label, width, n, d, words in [
            ('bad-48', 48, 0, 1, cases[64, 0, 1]),
            ('bad-16', 64, 16, 1, (0x9e670210, *cases[64, 0, 1][1:])),
            ('bad-17', 32, 0, 17, (*cases[32, 0, 1][:3], 0x9e660211)),
        ]:
            bad[label] = witness(label, width, n, d, words)
        for body, rejected in [(positive, {}), (''.join(bad.values()), bad)]:
            (root/'src/Lib.antt').write_text(model + body)
            p = subprocess.run([os.environ.get('ANTT', 'antt'), 'check', '--no-cache',
                                '--no-advice', '-j', '1', 'src/Lib.antt'], cwd=root,
                               text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            names = set(re.findall(r'in `(bad-[\d-]+)`', p.stdout))
            if (p.returncode != int(bool(rejected)) or names != set(rejected)
                    or f'{len(rejected)} rejected, 0 with holes' not in p.stdout):
                raise RuntimeError(p.stdout[:2000])
            print(p.stdout.splitlines()[-1].split(';')[0])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--object', type=Path, default=os.environ.get('M6_NATIVE_OBJECT'))
    run(parser.parse_args().object)
