# SPDX-License-Identifier: Apache-2.0
"""Replay logical-immediate guard and mask proofs, optionally on selected object words."""
import argparse
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent


def witnesses(obj):
    # Reuse M7-logic-imm's independent symbol ordering and Mid literal manifest.
    examples = runpy.run_path(str(HERE.parent/'M7-logic-imm/check.py'))['examples']
    for name, sf, op, left, literal, words in examples(obj):
        if len(words) != 2:
            continue  # register fallback, outside this instruction family
        word, ret = words
        field = word >> 10 & 8191
        yield f"""
pub {name} : (encode {sf} {op} {field} 0 0 ≡ {word}) × (◌≡◌ {{A = ℕ}} {ret} 0xd65f03c0)
    × (guard {word} ≡ true) × ((regs : ℕ → ℕ) (i : ℕ) →
    run {word} regs i ≡ cond (eqb i 0) (mid {sf} {op} {left} (regs 0) {literal}) (regs i))
{name} = let ok = selected-run {sf} {op} {field} 0 0 {literal} {left}
    omega omega omega omega omega refl in (refl, refl, ok.0, ok.1)
"""


def main(obj):
    cmd = [os.environ['ANTT'], 'check', '-j', '1', '--no-cache', '--no-advice']
    source = (HERE/'src/Lib.antt').read_text()
    cases = list(witnesses(obj)) if obj else []
    if obj and len(cases) != 48:
        raise ValueError('expected 48 direct logical immediate fixtures')
    bad = {name: f'guard {word} ≡ true' for name, word in {
        'rd-reserved': 0x12000012, 'rn-reserved': 0x12000240,
        'w-with-n': 0x12400000, 'ands': 0x72000000, 'ones': 0x12007C00,
        'no-element': 0x1200FC00, 'size-one': 0x1200F800}.items()}
    bad.update({'bad-literal': 'round-trip 0 0x12001C00 254 ≡ true',
                'wrong-count': 'decoded 0 7 ≡ 127',
                'wrong-width': 'decoded 0 0 ≡ 4294967297',
                'wrong-rotation': 'decoded 1 4161 ≡ 3',
                'wrong-copies': 'decoded 1 60 ≡ 1'})
    project = json.loads((HERE/'antt-project.json').read_text())
    project['mounts'] = {k: str((HERE/v).resolve()) for k, v in project['mounts'].items()}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'antt-project.json').write_text(json.dumps(project))
        path = root/'src/Lib.antt'
        path.parent.mkdir()
        path.write_text(source + ''.join(cases))
        subprocess.run([*cmd, path], check=True, timeout=600)
        path.write_text(source + ''.join(
            f'\npub {name} : {claim}\n{name} = refl\n' for name, claim in bad.items()))
        run = subprocess.run([*cmd, path], capture_output=True, text=True, timeout=600)
        log = run.stdout + run.stderr
        missed = [name for name in bad if f'in `{name}`' not in log]
        if run.returncode != 1 or missed:
            raise ValueError((missed, log[:1500]))
    print(f'Checked {len(cases)} object witnesses and rejected {len(bad)} false claims')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--object', type=Path, default=os.environ.get('M6_O3_OBJECT'))
    main(parser.parse_args().object)
