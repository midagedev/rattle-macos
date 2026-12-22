# SPDX-License-Identifier: Apache-2.0
"""Check a retained baseline main containing a sequence of literal tests."""
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
PORT = HERE.parent


def render(names, functions, manifest):
    if not manifest['calls'] or not functions or len(names) < 2:
        raise ValueError('expected calls and at least one leaf before main')
    known = {f['name'] for f in functions} & set(names[:-1])
    if any(t['name'] not in known for t in manifest['calls']):
        raise ValueError('unselected call target')
    trap = functions[0]['trap']
    if type(trap) is not int or trap < 0 or any(f['trap'] != trap for f in functions):
        raise ValueError('inconsistent trap')
    source = (HERE/'SequenceARM.antt').read_text()
    root = len(names)-1
    return {'SequenceARM': source.replace('ROOT_BATCH', f'batch{root}')
            .replace('TRAP', str(trap)).replace('ROOT_SLOT', '.1'*root+'.0')}


def controls(names, binary, pc):
    """Negative checks against the first ordinary conditional call."""
    import struct

    words = struct.unpack_from('<40I', binary, pc - 0x100000000)
    bl = next(i for i, w in enumerate(words) if w >> 26 == 37)
    flag = words.index(0x1a9f07f1)
    test = next(i for i, w in enumerate(words) if w & 0xff00001f == 0x54000000)
    # In the supported baseline shape the first reload is the instruction
    # before the first CMP (possibly with a preceding MOV in between).
    reload = next(i for i, w in enumerate(words) if w & ~0x1ff000 == 0xf84003a6)
    cases = [
        ('argument', 7, words[7] ^ 32),
        ('target', bl, words[bl] ^ 1),
        ('link', bl, words[bl] & ~(1 << 31)),
        ('reload', reload, words[reload] ^ 0x8000),
        ('condition', flag, words[flag] ^ 0x1000),
        ('branch', test, words[test] ^ 1),
        ('early', test + 2, 0xd503201f),
    ]
    text = f"""from Prim.Native.Nat use ℕ, ◌+◌
from std.List use [], ◌∷◌, ◌++◌
from native.List use take, drop
from std.Path use ◌≡◌, refl
from std.Bool use Bool, false
from Validate.ManyLayout use batch{len(names)-1} as root
from Validate.SequenceMir use tests, success
from Validate.SequenceARM use check, code, frame

abbrev pub corrupt : ℕ → ℕ → Bool
corrupt i w = check (drop 7 (take i code ++ [ w ] ++ drop (i + 1) code))
    (root.pc + 28) frame tests success
"""
    for name, i, word in cases:
        text += f"\npub reject-{name} : corrupt {i} {word} ≡ false\nreject-{name} = refl\n"
    return text + """
pub reject-success : check (drop 7 code) (root.pc + 28) frame tests (success + 1) ≡ false
reject-success = refl
"""


def stage(exe, work, mutations):
    base = runpy.run_path(str(PORT/'M7-validate/check.py'))
    many = runpy.run_path(str(PORT/'M7-rto-many/check.py'))
    mir = runpy.run_path(str(PORT/'M7-sequence-mir/sequence_mir.py'))
    proof = exe.with_name(exe.name+'.build')/'prove'
    data = (proof/(exe.name+'.mir')).read_bytes()
    binary = exe.read_bytes()
    proposal = mir['manifest'](data)
    selected = list(dict.fromkeys(t['name'] for t in proposal['calls']))
    verdict, image, groups, functions, _ = base['inputs'](exe, selected)
    if (data, binary) != (verdict, image):
        raise ValueError('input changed during signature check')
    reason, names, _ = many['inspect_profile'](proof, data, binary, groups)
    if reason:
        raise ValueError(reason)
    src = base['stage'](work, data, binary, groups, functions)
    modules = many['render'](proof, data, binary, groups)
    modules['FetchSlide'] = (PORT/'M7-validate-leaf/FetchSlide.antt').read_text()
    modules.update(mir['render'](data, {'functions': functions}, proposal))
    modules.update(render(names, functions, proposal))
    if mutations:
        pc = base['symbols'](binary)[names[-1]+'.thunk'][0]
        modules['SequenceControls'] = controls(names, binary, pc)
    for k, v in modules.items():
        (src/(k+'.antt')).write_text(v)
    lib = src/'Lib.antt'
    lib.write_text(''.join(f'pub mod {k}\n' for k in modules) + lib.read_text())
    print(f"{len(functions)} distinct functions, {len(proposal['calls'])} BLs, success {proposal['success']}", flush=True)


def main():
    import argparse
    import os
    import subprocess
    from tempfile import TemporaryDirectory

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exe', type=Path)
    parser.add_argument('--work', type=Path)
    parser.add_argument('--mutations', action='store_true')
    args = parser.parse_args()
    with TemporaryDirectory(suffix='.noindex') as directory:
        work = (args.work or Path(directory)).resolve()
        stage(args.exe.resolve(), work, args.mutations)
        goal = 'SequenceControls' if args.mutations else 'SequenceARM'
        subprocess.run([os.getenv('ANTT', 'antt'), 'check', '-j', '1', '--no-advice',
                        '--no-cache', f'src/{goal}.antt'], cwd=work, check=True)


if __name__ == '__main__':
    main()
