# SPDX-License-Identifier: Apache-2.0
"""Check every W/X logical-immediate field and operand pair in the ABI adapter."""
import argparse
from pathlib import Path
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
BUILD = HERE.parents[1]/'rattle-mac/build.sh'


def run(root, mutation=None):
    source = root/'probe/main.rt'
    source.parent.mkdir()
    adapter = (HERE.parent/'M6-abi/adapter.rt').read_text()
    if mutation:
        old, new = mutation
        if adapter.count(old) != 1:
            raise ValueError('guard mutation no longer matches')
        adapter = adapter.replace(old, new)
    source.write_text(adapter + '\n' + (HERE/'fixture.rt').read_text())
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


def legal(width):
    # Construct the encoding from each legal element, without finding a
    # highest set bit or calling the compiler's bitmask encoder or decoder.
    masks = {}
    element = 2
    while element <= width:
        n = int(element == 64)
        for ones in range(1, element):
            imms = ((-2 * element) & 63) | (ones - 1)
            for rotation in range(64):
                field = (n << 12) | (rotation << 6) | imms
                if field in masks:
                    raise ValueError('ambiguous element size')
                # Bit i of ROR comes from bit i + rotation of the original run.
                masks[field] = sum(1 << i for i in range(width)
                                   if (i + rotation) % element < ones)
        element *= 2
    return masks


def verify(output):
    lines = output.splitlines()
    if len(lines) != 16385 or lines[-1] != 'complete':
        raise ValueError(f'incomplete guard sweep {lines[-1:]}')
    for sf, width, count, unique in [(0, 32, 3648, 1302), (1, 64, 7680, 5334)]:
        masks = legal(width)
        if len(masks) != count or len(set(masks.values())) != unique:
            raise ValueError('incorrect reference mask count')
        for field in range(8192):
            expected = f'{sf} {field} {masks.get(field, 0)}'
            found = lines[sf * 8192 + field]
            if found != expected:
                raise ValueError(f'expected {expected}, got {found}')
        print(f'{width}-bit: {count} legal fields, {8192-count} reserved, {unique} masks')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mutations', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        verify(run(Path(tmp)))
    print('67,108,864 logical immediate words checked')
    if args.mutations:
        for old, new, witness in [
            ('d >= 18', 'd >= 19', 0x12000012),
            ('n >= 18', 'n >= 19', 0x12000240),
            ('(w >> 10) & 0x1fff', '(w >> 10) & 0x0fff', 0x12400000),
            ('| 0x52000000 =>', '| 0x52000000 | 0x72000000 =>', 0x72000000),
        ]:
            with tempfile.TemporaryDirectory() as tmp:
                output = run(Path(tmp), (old, new))
            if output.splitlines()[-1:] != [f'mismatch {witness}']:
                raise ValueError(f'mutation {new} missed expected word 0x{witness:08x}')
        print('Four native guard mutants rejected at expected words')


if __name__ == '__main__':
    main()
