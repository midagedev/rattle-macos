# SPDX-License-Identifier: Apache-2.0
"""Certify the Mach-O stub destinations used by the Darwin start helper."""
import argparse
import os
from pathlib import Path
from runpy import run_path
import subprocess
import sys
from tempfile import TemporaryDirectory
import struct

HERE = Path(__file__).resolve().parent
PORT = HERE.parent


def numbers(xs):
    return '[ ' + ', '.join(map(str, xs)) + ' ]'


def names(binary):
    """Propose names in dyld order. AnTT re-encodes the full stream."""
    _, rows = run_path(str(PORT/'M7-rto-layout/check.py'))['commands'](binary)
    dyld = next(p for tag, p, n in rows if tag == 0x80000022)
    pos, size = struct.unpack_from('<II', binary, dyld+16)
    end = pos + size
    result = []
    pos += 1
    while pos < end and binary[pos] == 0x40:
        stop = binary.index(0, pos+1, end)
        result.append(binary[pos+1:stop])
        pos = stop + 3
        if pos >= end:
            raise ValueError('truncated dyld binding')
        pos += 3 if binary[pos] >= 128 else 2
    return result


def limitation(binary: bytes) -> str | None:
    """Use only after selecting the retained layout profile."""
    layout = run_path(str(PORT/'M7-rto-layout/check.py'))
    reason = layout['recipe_limitation'](binary)
    if reason:
        return reason
    _, rows = layout['commands'](binary)
    segs = [pos for tag, pos, _ in rows if tag == 25]
    if len(segs) != 5:
        return 'expected the five-segment startup layout'
    stub, got = segs[1]+152, segs[2]+72
    if (struct.unpack_from('<Q', binary, stub+40)[0] != 159*12
            or struct.unpack_from('<Q', binary, got+40)[0] != 162*8):
        return 'expected 159 stubs and 162 GOT entries'
    return None


def supports(binary: bytes) -> bool:
    return limitation(binary) is None


def render(binary):
    src = (HERE/'StartupBindings.antt').read_text()
    src = src.replace('BIND_NAMES', '[\n    '+',\n    '.join(numbers(b) for b in names(binary))+'\n]')
    src = src.replace('SYSTEM_NAME', numbers(b'/usr/lib/libSystem.B.dylib\0'))
    return {'StartupBindings': src, 'StartupStubs': stubs(binary)}

# Service name and GOT index, grouped by the actual helper call offsets.
SERVICES = [
    ('_strlen', 141, (0x5c, 0x94, 0x108, 0x164, 0x1d0, 0x45c)),
    ('_mmap', 88, (0xd0, 0x3c4)),
    ('_memcpy', 82, (0x11c, 0x1e4)),
    ('_write', 160, (0x15c, 0x174, 0x188, 0x30c, 0x334, 0x378, 0x454, 0x46c)),
    ('_signal', 136, (0x21c,)),
    ('_sysctlbyname', 149, (0x248,)),
    ('_getrlimit', 61, (0x268,)),
    ('_getenv', 48, (0x2b4,)),
    ('___error', 1, (0x2cc, 0x418)),
    ('_strtoull', 144, (0x2e0,)),
    ('_mprotect', 89, (0x3dc,)),
    ('_munmap', 90, (0x3ec,)),
]


def stubs(binary):
    calls = sorted((off, index, name) for name, index, offsets in SERVICES for off in offsets)
    table = ',\n    '.join(f'({off}, {index}, {numbers(name.encode())})' for off, index, name in calls)
    certificate = '(refl, refl, refl, refl, refl, refl, refl, refl)'
    proof = ('('+certificate+',\n    ')*len(calls)+'refl'+')'*len(calls)
    raw = (HERE/'StartupStubs.antt').read_text()
    raw = raw.replace('EXTERNAL_CALLS', '[\n    '+table+'\n]').replace('CERTIFICATES', proof)
    raw = raw.replace('HELPER_NAME', numbers(b'_rattle_darwin_start'))
    raw = raw.replace('COMPLAIN_NAME', numbers(b'_rattle_complain'))
    _, rows = run_path(str(PORT/'M7-rto-layout/check.py'))['commands'](binary)
    pos = next(p for tag, p, n in rows if tag == 2)
    base, count, strs, size = struct.unpack_from('<4I', binary, pos+8)
    for i in range(count):
        start = strs+struct.unpack_from('<I', binary, base+16*i)[0]
        if binary.startswith(b'_rattle_complain\0', start):
            return raw.replace('COMPLAIN_ROW', str(i))
    raise ValueError('missing complaint helper')


def mutations(root, cmd, binary, helper, pages_source):
    _, rows = run_path(str(PORT/'M7-rto-layout/check.py'))['commands'](binary)
    info = next(p for tag,p,_ in rows if tag == 0x80000022)
    begin, length = struct.unpack_from('<II', binary, info+16)
    library = next(p for tag,p,_ in rows if tag == 12)
    strlen = binary.index(b'_strlen\0', begin, begin+length)
    site = helper-0x100000000+0x5c
    stub = site + (struct.unpack_from('<I', binary, site)[0] % (1 << 26))*4
    path = root/'src/Image.antt'
    original = path.read_text()
    bindings = root/'src/StartupBindings.antt'
    original_bindings = bindings.read_text()
    for label, pos, mask, goal in [
        ('libSystem path', library+29, 1, 'bindings-ok'),
        ('import name', strlen+1, 1, 'certified'),
        ('BL redirected', site, 3, 'certified'),
        ('ADRP page', stub+3, 0x20, 'certified'),
        ('LDR slot', stub+5, 4, 'certified'),
        ('BR register', stub+8, 0x20, 'certified'),
    ]:
        try:
            bad = bytearray(binary)
            bad[pos] ^= mask
            if not supports(bad):
                raise RuntimeError('unexpected profile downgrade: '+label)
            path.write_text(pages_source(bad))
            bindings.write_text(render(bytes(bad))['StartupBindings'])
            result = subprocess.run(cmd, cwd=root, text=True, capture_output=True)
            if result.returncode != 1 or f'in `{goal}`' not in result.stdout+result.stderr:
                raise RuntimeError(f'unexpected {label} result: {result.stdout} {result.stderr}')
            print('Rejected', label, flush=True)
        finally:
            path.write_text(original)
            bindings.write_text(original_bindings)


def render_registers():
    """Optional register-state proof. Append after render(binary)."""
    n = sum(len(offsets) for _, _, offsets in SERVICES)
    proof = '(((refl, refl), omega, refl),\n    '*n+'refl'+')'*n
    raw = (HERE/'StartupRegisters.antt').read_text()
    return {'StartupRegisters': raw.replace('VALID_CALLS', proof)}


def register_mutations(root, cmd):
    path = root/'src/StartupRegisters.antt'
    src = path.read_text()
    for label, old, new, goal in [
        ('wrong BL continuation', '(site + 4)', '(site + 8)', 'single'),
        ('LR sent to X29', 'put r 30 (link', 'put r 29 (link', 'via'),
        ('stack clobbered', 'put r 30 (link', 'put (put r 31 0) 30 (link', 'via'),
        ('truncated pointer', 'load 8 m addr', 'load 4 m addr', 'via'),
        ('BR uses X17', 'final (jump / 32 % 32)', 'final 17', 'via'),
    ]:
        if old not in src:
            raise RuntimeError('stale mutation: '+label)
        try:
            path.write_text(src.replace(old, new, 1))
            result = subprocess.run(cmd, cwd=root, text=True, capture_output=True)
            if result.returncode != 1 or f'in `{goal}`' not in result.stdout+result.stderr:
                raise RuntimeError(f'unexpected {label} result: {result.stdout} {result.stderr}')
            print('Rejected', label, flush=True)
        finally:
            path.write_text(src)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exe', type=Path)
    parser.add_argument('--work', type=Path)
    parser.add_argument('--mutations', action='store_true')
    parser.add_argument('--registers', action='store_true')
    args = parser.parse_args()
    sys.path.insert(0, str(PORT/'M7-validate'))
    from check import inputs, stage, symbols, pages_source
    exe = args.exe.resolve()
    proof = exe.with_name(exe.name+'.build')/'prove'
    data, binary, groups, selected, top = inputs(exe, [], None, True)
    layout = run_path(str(PORT/'M7-rto-layout/check.py'))
    with TemporaryDirectory(suffix='.noindex') as temp:
        root = args.work.resolve() if args.work else Path(temp)
        root.mkdir(exist_ok=True)
        src = stage(root, data, binary, groups, selected, top)
        child = next(s for s in selected if s['name'] == top['callee'])
        if not layout['supports'](binary, proof, top, child):
            raise ValueError('expected the two-batch layout')
        if not supports(binary):
            raise ValueError(limitation(binary))
        objects = run_path(str(PORT/'M7-rto-call/check.py'))
        modules = objects['render_checked'](proof, top, child)
        modules.update(layout['render'](proof, top, child))
        modules.update(layout['render_recipes']())
        modules.update(render(binary))
        if args.registers:
            modules.update(render_registers())
        for name, module in modules.items():
            (src/(name+'.antt')).write_text(module)
        (src/'Lib.antt').write_text(''.join(f'pub mod {p.stem}\n' for p in sorted(src.glob('*.antt')) if p.stem!='Lib'))
        cmd = [os.environ['ANTT'], 'check', '-j', '1', '--no-advice', 'src/StartupStubs.antt']
        run = cmd[:-1]+['src/StartupRegisters.antt'] if args.registers else cmd
        subprocess.run(run+['--no-cache'], cwd=root, check=True)
        if args.mutations:
            if args.registers:
                register_mutations(root, run)
            mutations(root,cmd,binary,symbols(binary)['_rattle_darwin_start'][0],pages_source)
        print('Certified startup helper and complaint bindings for', top['name'])


if __name__ == '__main__':
    main()
