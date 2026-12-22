# SPDX-License-Identifier: Apache-2.0
"""Stage the one-call proof with the existing native M7-grammar validator."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
GRAMMAR = HERE.parent / 'M7-grammar'
# The grammar, validator and this project all have a check.py entry point.
spec = spec_from_file_location('m7_grammar_driver', GRAMMAR / 'check.py')
grammar = module_from_spec(spec)
spec.loader.exec_module(grammar)
sys.path.append(str(GRAMMAR))

base_probe = grammar.probe
base_modules = grammar.stage_modules
base_reject = grammar.reject_changes


def probe(path, families=()):
    text = base_probe(path)
    imports, body = (HERE / 'Decoded.antt').read_text().split('abbrev pub decoded :')
    text = imports + text + '\nabbrev pub decoded :' + body
    extra, proof = (HERE / 'Packed.antt').read_text().split('PACKED_TEMPLATE')
    payload = (HERE.parent / 'M7-mir-step/Payload.antt').read_text()
    bridge = (HERE.parent / 'M7-validate/Bridge.antt').read_text()
    callee = payload[payload.index('abbrev pub callee-prefix :'):payload.index('abbrev pub literal :')]
    packed = bridge[bridge.index('abbrev pub prefix :'):bridge.index('abbrev pub read-op :')]
    if callee in text:
        callee = ''
    text = extra + text + '\n' + callee + packed + proof
    for family in ('Wide', 'Binary', 'Caller', *families):
        template = (HERE / f'{family}Packed.antt').read_text()
        imports, proof = (HERE / f'{family}Decoded.antt').read_text().split(family.upper() + '_TEMPLATE')
        text = imports + text + '\n' + template + proof
    if path:
        text += '\n' + (HERE / 'ImageResult.antt').read_text()
    return text


def stage_modules(path, work, root, args, families=()):
    base_modules(path, work, root, args)
    root = work / 'Lib.antt'
    source = root.read_text()
    if source.count('pub mod Probe') != 1:
        raise ValueError('expected one native MIR probe')
    modules = ('Dispatch', 'Leaves', 'Wide', 'Binary', 'Call', *families)
    additions = ''.join(f'pub mod {module}\n' for module in modules)
    root.write_text(source.replace('pub mod Probe', additions + 'pub mod Probe'))
    for module in modules:
        name = module + '.antt'
        source = (HERE / 'src' / name).read_text()
        (work / name).write_text(source.replace('from A64Dispatch.', 'from Rattle.mir.specs.'))
        args.extend(['--antt', f'{name}={work}/{name}'])


def reject_changes(work, command):
    base_reject(work, command)
    target = work / 'Probe.antt'
    good = target.read_text()
    try:
        target.write_text(good + """
pub bad-width : decoded (wide-packed 1 false 4096) ≡ wide-fn word-ty false 4096
bad-width = (parse16 false 4096 omega).2

pub bad-high-byte : decoded (wide-packed 3 true 4096) ≡ wide-fn long-ty true 0
bad-high-byte = (parse64 true 4096 omega).2
""")
        result = subprocess.run(command, cwd=work, text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT)
        if result.returncode <= 0 or not all(s in result.stdout for s in
                                             ('Probe.antt:', 'bad-width =', 'bad-high-byte =')):
            raise RuntimeError('missing packed proof failure\n' + result.stdout[:2000])
        print('Rejected changed width and high byte')
    finally:
        target.write_text(good)


if __name__ == '__main__':
    grammar.probe = probe
    grammar.stage_modules = stage_modules
    grammar.reject_changes = reject_changes
    grammar.main()
    print('Checked one direct run_function call, callee result and caller continuation')
