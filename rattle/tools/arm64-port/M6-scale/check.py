# SPDX-License-Identifier: Apache-2.0
"""Check Mid literal multiplication against independent ARM64 encodings."""
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
BUILD = HERE.parents[1]/'rattle-mac/build.sh'


def probe(work):
    o3 = HERE.parent/'M6-o3'
    src = work/'src'
    src.mkdir()
    shutil.copyfile(HERE/'main.rt', src/'main.rt')
    shutil.copyfile(o3/'select.rt', src/'select.rt')
    rows = []
    for row in (o3/'crates').read_text().splitlines():
        name, path, *deps = row.split()
        if name not in ('object', 'link', 'pool', 'refusal'):
            rows.append(' '.join([name, str((o3/path).resolve()), *deps]))
        if name == 'mir':
            break
    rows.append(f"probe {src/'main.rt'} core std mir arm64_encode o3_eval mid machine ids mid_func")
    manifest = work/'probe.crates'
    manifest.write_text('\n'.join(rows)+'\n')
    exe = work/'probe'
    subprocess.run(['bash', BUILD, manifest, '-o', exe], check=True)
    return subprocess.check_output([exe], text=True)


def shift(width, k, d, n):
    base = 0x53000000 if width == 32 else 0xd3400000
    return base | ((-k % width) << 16) | ((width-1-k) << 10) | (n << 5) | d


def expected(width, left, bits):
    k = bits.bit_length()-1
    if 0 <= k < width and bits == 1 << k:
        return [shift(width, k, 0, 1), 0xd65f03c0]
    words = []
    for i in range(4):
        half = bits >> (16*i) & 65535
        if i == 0 or half:
            base = 0xd2800010 if i == 0 else 0xf2800010
            words.append(base | (i << 21) | (half << 5))
    a, b = (16, 1) if left else (1, 16)
    mul = 0x1b007c00 if width == 32 else 0x9b007c00
    return words + [mul | (b << 16) | (a << 5), 0xd65f03c0]


def verify(trace):
    factors = [0, 3, 15, 17, 2**64-1] + [1 << i for i in range(64)]
    todo = {(w, str(left).lower(), bits): expected(w, left, bits)
            for w in (32, 64) for left in (True, False) for bits in factors}
    for line in trace.splitlines():
        width, left, bits, *words = line.split()
        key = int(width), left, int(bits)
        if list(map(int, words)) != todo.pop(key):
            raise ValueError(f'unexpected scale instruction sequence {line}')
    if todo:
        raise ValueError(f'missing {len(todo)} scale cases')
    print('192 immediate shifts and 84 retained MUL sequences passed')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        verify(probe(Path(tmp)))
