# SPDX-License-Identifier: Apache-2.0
"""Propose startup symbol rows and check the signed native image with AnTT."""
import argparse
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent


def render(binary, top, symbols):
    """Return the Validate.Startup module. Each proposed symbol is rechecked."""
    table = symbols(binary)
    cmd = 32
    for _ in range(struct.unpack_from('<I', binary, 16)[0]):
        tag, size = struct.unpack_from('<II', binary, cmd)
        if tag == 2:
            break
        cmd += size
    else:
        raise ValueError('no symbol table')
    base, count, strings, size = struct.unpack_from('<IIII', binary, cmd + 8)
    names = (b'_settings', b'_input_bounds', b'rattle.PointersStart', b'rattle.PointersEnd')
    for i in range(count):
        index, _, _, _, pc = struct.unpack_from('<IBBHQ', binary, base + 16*i)
        name = binary[strings+index:binary.index(0, strings+index, strings+size)]
        if name in names:
            table[name.decode()] = pc, i
    src = (HERE / 'Startup.antt').read_text()
    for marker, name in [('MAIN', '_main'), ('DARWIN', '_rattle_darwin_start'),
                         ('OVERFLOW', '_overflow'), ('BOUNDS', '_input_bounds'),
                         ('SETTINGS', '_settings'), ('FIRST', 'rattle.PointersStart'),
                         ('LAST', 'rattle.PointersEnd'), ('THUNK', top['name'] + '.thunk')]:
        pc, i = table[name]
        if marker == 'THUNK' and pc != top['pc']:
            raise ValueError('entry PC differs from thunk')
        spelling = '[ ' + ', '.join(map(str, name.encode())) + ' ]'
        src = src.replace(marker + '_NAME', spelling)
        src = src.replace(marker + '_PC', str(pc)).replace(marker + '_ROW', str(i))
    return src


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exe', type=Path)
    parser.add_argument('--work', type=Path)
    parser.add_argument('--mutations', action='store_true')
    a = parser.parse_args()
    sys.path.insert(0, str(HERE.parent/'M7-validate'))
    from check import inputs, stage, symbols, pages_source
    data, binary, groups, selected, top = inputs(a.exe.resolve(), [], None, True)
    with TemporaryDirectory() as temp:
        root = a.work.resolve() if a.work else Path(temp)
        root.mkdir(exist_ok=True)
        src = stage(root, data, binary, groups, selected, top)
        module = render(binary, top, symbols)
        (src/'Startup.antt').write_text(module)
        (src/'Lib.antt').write_text(''.join(f'pub mod {path.stem}\n'
            for path in sorted(src.glob('*.antt')) if path.stem != 'Lib'))
        command = [os.environ['ANTT'], 'check', '-j', '1', '--no-advice', 'src/Startup.antt']
        subprocess.run(command + ['--no-cache'], cwd=root, check=True)
        print('Checked startup through', top['name'], hex(top['pc']), flush=True)
        if a.mutations:
            # Only the staged pages change. The signed binary and the proposal
            # stay intact, so the negative checks must fail inside the kernel.
            cmd = 32
            while struct.unpack_from('<I', binary, cmd)[0] != 0x80000028:
                cmd += struct.unpack_from('<I', binary, cmd+4)[0]
            start = struct.unpack_from('<Q', binary, cmd+8)[0]
            for label, pos, bit, proof in (
                ('entry offset', cmd+8, 4, 'header'),
                ('C helper BL', start+80, 1, 'arguments'),
                ('stack failure B', start+88, 1, 'failed'),
                ('pointer table bypass', start+168, 32, 'shape'),
                ('main BL', start+200, 1, 'call'),
                ('status register', start+204, 32, 'shape'),
                ('frame restore', start+232, 1, 'shape'),
            ):
                changed = bytearray(binary)
                changed[pos] ^= bit
                (src/'Image.antt').write_text(pages_source(changed))
                result = subprocess.run(command, cwd=root, text=True, capture_output=True)
                log = result.stdout + result.stderr
                if result.returncode != 1 or f'in `{proof}`' not in log:
                    raise ValueError(label, log[:800])
                print('Rejected', label, 'in', proof, flush=True)
            (src/'Image.antt').write_text(pages_source(binary))


if __name__ == '__main__':
    main()
