# SPDX-License-Identifier: Apache-2.0
"""Compile the unchanged selector and adapter, then execute selected leaf words."""
import ctypes
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
O3 = HERE.parent/'M6-o3'
sys.path.insert(0, str(HERE.parent/'M7-writes'))
from measure import section


def probe(root):
    main = root/'main.rt'
    main.write_text((HERE.parent/'M6-abi/adapter.rt').read_text() + '\n' + (HERE/'probe.rt').read_text())
    shutil.copyfile(O3/'select.rt', root/'select.rt')
    deps = ['core', 'std', 'arm64_encode', 'object', 'machine', 'mid', 'ids', 'mid_func', 'o3_eval', 'mir']
    rows = []
    for line in (O3/'crates').read_text().splitlines():
        name, path, *needs = line.split()
        if name in deps or name in ('wide_limits', 'support', 'limits', 'base', 'encoding', 'pool', 'stack'):
            rows.append(' '.join([name, str((O3/path).resolve()), *needs]))
    rows.append(' '.join(['probe', str(main), *deps]))
    manifest = root/'probe.crates'
    manifest.write_text('\n'.join(rows)+'\n')
    exe = root/'probe'
    subprocess.run(['bash', HERE.parents[1]/'rattle-mac/build.sh', manifest, '-o', exe], check=True)
    output = subprocess.check_output([exe], text=True, timeout=30)
    *groups, end = output.split('end\n')
    if len(groups) != 8 or end != 'done\n':
        raise ValueError(output)
    return [list(map(int, row.splitlines())) for row in groups]


def native(root, groups):
    cases = [(width, n, d) for width in (32, 64) for n, d in ((0, 0), (1, 1), (0, 2), (1, 0))]
    asm = ['.text', '.p2align 2']
    for i, (width, n, d) in enumerate(cases):
        first = f'fmov s16, w{n}' if width == 32 else f'fmov d16, x{n}'
        asm.extend([f'.globl _count{i}', f'_count{i}:', first, 'cnt v16.8b, v16.8b',
                    'addv b16, v16.8b', f'fmov x{d}, d16'])
        if d:
            asm.append(f'mov x0, x{d}')
        asm.append('ret')
    obj = root/'count.o'
    subprocess.run(['clang', '-arch', 'arm64', '-x', 'assembler', '-c', '-', '-o', obj],
                   input='\n'.join(asm)+'\n', text=True, check=True)
    expected = b''.join(struct.pack('<I', w) for group in groups for w in group)
    if bytes(section(obj.read_bytes())) != expected:
        raise ValueError(('selector differs from Apple assembler', groups))
    lib = root/'count.dylib'
    subprocess.run(['clang', '-arch', 'arm64', '-dynamiclib', obj, '-o', lib], check=True)
    loaded = ctypes.CDLL(str(lib))
    mask = (1 << 64)-1
    inputs = [0, mask, 0xffffffff00000000, 0x80000000, 0xaaaaaaaa55555555]
    inputs.extend(1 << j for j in range(64))
    for i, (width, n, _) in enumerate(cases):
        fn = getattr(loaded, f'count{i}')
        fn.argtypes = [ctypes.c_uint64, ctypes.c_uint64]
        fn.restype = ctypes.c_uint64
        for x in inputs:
            args = [x, x ^ mask]
            if fn(*args) != bin(args[n] & ((1 << width)-1)).count('1'):
                raise ValueError((i, x))
    print(len(cases)*len(inputs), 'native results, 2048 register pairs and 24 branch targets checked')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        native(root, probe(root))
