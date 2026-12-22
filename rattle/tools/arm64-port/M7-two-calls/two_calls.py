# SPDX-License-Identifier: Apache-2.0
"""Stage the additional caller parse in the native denotation probe."""
from pathlib import Path

HERE = Path(__file__).resolve().parent


def extend_probe(probe):
    imports, proof = (HERE / 'Decoded.antt').read_text().split('PROBE_HERE')
    return imports + probe + '\n' + proof


def negative_probe(probe):
    """Append intentionally false parse claims for a separate native rejection run."""
    if 'pub parse-main-twice :' not in probe:
        raise ValueError('stage the two-call decoder before its controls')
    unfolded, = [line for line in (HERE / 'Decoded.antt').read_text().splitlines()
                 if line.startswith('unfolding ')]
    text = probe + """
abbrev pub test-twice : Bytes
test-twice = twice-packed 0xb9cae8c7b1528f83 40
"""
    names = []
    # Keep the outer frame valid and change only one byte in a statement.
    for name, offset, wrong in [('first-destination', 30, 0), ('second-target', 60, 0),
                                ('second-argument', 75, 0), ('return-local', 78, 1)]:
        label = 'wrong-twice-' + name
        text += f"""
pub {label} :
    decoded (take {offset} test-twice ++ [ {wrong} ] ++ drop {offset+1} test-twice)
    ≡ twice-fn 0xb9cae8c7b1528f83 40
{unfolded}
{label} = refl
"""
        names.append(label)
    return text, names


def reject_changes(work, command):
    """Run after a clean MIR contracts check in the validator's temporary project."""
    import subprocess
    target = work / 'Probe.antt'
    good = target.read_text()
    bad, names = negative_probe(good)
    try:
        target.write_text(bad)
        result = subprocess.run(command, cwd=work, text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT)
        if result.returncode != 1 or 'Probe.antt:' not in result.stdout or not all(
                f'{name} = refl' in result.stdout for name in names):
            raise RuntimeError('missing two-call rejection\n' + result.stdout[:2000])
        print('Rejected', ', '.join(names))
    finally:
        target.write_text(good)
