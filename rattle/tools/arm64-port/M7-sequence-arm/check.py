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


def run_source(names):
    if len(names) < 2:
        raise ValueError('expected at least a leaf and a root')
    return (HERE/'SequenceArmRun.antt').read_text().replace('ROOT_BATCH', f'batch{len(names)-1}')


def mapped_source(names, manifest):
    order = [names.index(t['name']) for t in manifest['calls']]
    if not order or len(set(names)) != len(names) or len(names)-1 in order:
        raise ValueError('expected distinct named leaves before the root')
    proof = '((refl, refl, refl, refl, refl), '*len(order) + 'refl' + ')'*len(order)
    return ((HERE/'SequenceArmMapped.antt').read_text()
            .replace('CALL_INDICES', '[ '+', '.join(map(str, order))+' ]')
            .replace('ROW_PROOF', proof)
            .replace('ROOT_BATCH', f'batch{len(names)-1}'))


def mapped_body():
    return """
pub mapped-execution : (z s k f l : ℕ) (m : Store) (noise : Noise) (align : z % 4 ≡ 0)
    (fits : vm + vm-size + z ≤ 2 ^ 64) (low : s < 2 ^ 63)
    (room : k + frame + 144 ≤ s) (stack : s % 16 ≡ 0) →
    let ok = validated Returns machines z s k align fits low room stack in
    Exact groups tests machines × Indexed × Layout × Execution Returns z s k ×
        Restored s frame f l m success (mapped-root groups z s k f l m noise ok.1)
mapped-execution z s k f l m noise align fits low room stack =
    let done = mapped-completed groups machines z s k f l m noise align fits low room stack in
    (exact, done.0, done.1, done.2, done.3)
"""


def mapped_join():
    """Native VSequenceMappedReturn, after VSequenceReturn and VSequenceArmMapped."""
    return """-- SPDX-License-Identifier: Apache-2.0
from Prim.Native.Nat use ℕ, ◌+◌, ◌%◌, ◌^◌, ◌<◌, ◌≤◌
from std.Path use ◌≡◌
from Rattle.mir.specs.VMachine use vm, vm-size
from Rattle.mir.specs.VManyLayout use Layout
from Rattle.mir.specs.VSequenceMir use tests, success
from Rattle.mir.specs.VSequenceARM use validated, frame, Execution
from Rattle.mir.specs.VSequenceArmRun use Exact, Noise, Restored
from Rattle.mir.specs.VSequenceArmMapped use Indexed, completed as mapped-completed, run-root as mapped-root
from Rattle.mir.specs.VLeaf use Store
from Rattle.mir.specs.VLib use groups
from Rattle.mir.specs.VSequenceLeaf use Returns, machines
from Rattle.mir.specs.VSequenceReturn use exact
""" + mapped_body()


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


def use_leaves(src, names, functions, proposal, mutations):
    """Link the portable machine contracts into the concrete run proof."""
    leaf = runpy.run_path(str(PORT/'M7-sequence-leaf/sequence_leaf.py'))
    lib = src/'Lib.antt'
    text = lib.read_text()
    text = text.replace('abbrev pub groups :', f'''from Validate.SequenceProof use entry-pos, exact-entry, references
from Validate.ManyLayout use batch{len(names)-1} as root-batch

abbrev pub groups :''')
    # Oracle quantifies over all operation families, including unused ones.
    for module, packed in [('Wide', 'Wide'), ('Pair', 'Binary'), ('Logical', 'Logical'),
                           ('Compare', 'Compare'), ('Select', 'Select')]:
        if not (src/(module+'.antt')).exists():
            template = (PORT/'M7-validate'/(module+'.antt')).read_text()
            source = (PORT/'M7-denotation'/(packed+'Packed.antt')).read_text()
            (src/(module+'.antt')).write_text(template.replace(packed.upper()+'_PACKED', source))
            text = f'pub mod {module}\n'+text
    text = leaf['stage'](src, text, {'functions': functions}, proposal)
    (src/'SequenceArmRun.antt').write_text(run_source(names))
    (src/'OracleMapped.antt').write_bytes((PORT/'M7-sequence-leaf/Mapped.antt').read_bytes())
    (src/'SequenceArmMapped.antt').write_text(mapped_source(names, proposal))
    imports = """pub mod SequenceArmRun
pub mod OracleMapped
pub mod SequenceArmMapped
from Validate.SequenceArmMapped use Indexed, completed as mapped-completed, run-root as mapped-root
from Prim.Native.Nat use ◌+◌, ◌%◌, ◌^◌, ◌<◌, ◌≤◌
from Validate.Machine use vm, vm-size
from Validate.ManyLayout use Layout
from Validate.SequenceMir use tests, success
from Validate.SequenceARM use All, test-returns, validated, frame, Execution
from Validate.SequenceArmRun use Exact, completed, Noise, Restored, run-root
from ValidateLeaf use Store
"""
    if mutations:
        imports += 'from Validate.SequenceControls use reject-success\n'
    text = text.replace('abbrev pub groups :', imports+'abbrev pub groups :')
    cert = 'refl'
    for j in reversed(range(len(proposal['calls']))):
        cert = f'(machine-{j}, {cert})'
    lib.write_text(text+f"""
pub same-entry : root-batch.at ≡ entry-pos
same-entry = refl

abbrev pub machines : All (test-returns Returns) tests
machines = {cert}
""" + join_body(len(proposal['calls'])) + mapped_body())


def join_body(count):
    if type(count) is not int or count < 1:
        raise ValueError('expected positive call count')
    exact = '((refl, refl, refl), '*count + 'refl' + ')'*count
    return f"""
pub exact : Exact groups tests machines
exact = {exact}

pub executed : (z s k f l : ℕ) (m : Store) (noise : Noise) (align : z % 4 ≡ 0)
    (fits : vm + vm-size + z ≤ 2 ^ 64) (low : s < 2 ^ 63)
    (room : k + frame + 144 ≤ s) (stack : s % 16 ≡ 0) →
    let ok = validated Returns machines z s k align fits low room stack in
    Layout × Execution Returns z s k ×
        Restored s frame f l m success (run-root groups z s k f l m noise ok.1)
executed = completed groups machines
"""


def run_join(count):
    """Native VSequenceReturn, staged after VSequenceLeaf and VSequenceArmRun."""
    return """-- SPDX-License-Identifier: Apache-2.0
from Prim.Native.Nat use ℕ, ◌+◌, ◌%◌, ◌^◌, ◌<◌, ◌≤◌
from std.Path use ◌≡◌, refl
from Rattle.mir.specs.VMachine use vm, vm-size
from Rattle.mir.specs.VManyLayout use Layout
from Rattle.mir.specs.VSequenceMir use tests, success
from Rattle.mir.specs.VSequenceARM use validated, frame, Execution
from Rattle.mir.specs.VSequenceArmRun use Exact, completed, Noise, Restored, run-root
from Rattle.mir.specs.VLeaf use Store
from Rattle.mir.specs.VLib use groups
from Rattle.mir.specs.VSequenceLeaf use Returns, machines
""" + join_body(count)


def stage(exe, work, mutations, execute=False):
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
    if execute:
        use_leaves(src, names, functions, proposal, mutations)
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
    parser.add_argument('--execute-proof', action='store_true')
    args = parser.parse_args()
    with TemporaryDirectory(suffix='.noindex') as directory:
        work = (args.work or Path(directory)).resolve()
        stage(args.exe.resolve(), work, args.mutations, args.execute_proof)
        goal = 'Lib' if args.execute_proof else 'SequenceControls' if args.mutations else 'SequenceARM'
        subprocess.run([os.getenv('ANTT', 'antt'), 'check', '-j', '1', '--no-advice',
                        '--no-cache', f'src/{goal}.antt'], cwd=work, check=True)


if __name__ == '__main__':
    main()
