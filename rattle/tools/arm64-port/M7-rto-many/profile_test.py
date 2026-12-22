# SPDX-License-Identifier: Apache-2.0
"""Preflight checks without modifying any of the retained files."""
from pathlib import Path
import runpy
import sys
from unittest.mock import patch


def test(exe):
    here = Path(__file__).resolve().parent
    api = runpy.run_path(str(here/'check.py'))
    profile = api['inspect_profile']
    proof = exe.with_name(exe.name+'.build')/'prove'
    data = (proof/(exe.name+'.mir')).read_bytes()
    image = exe.read_bytes()
    args = (proof, data, image, None)
    reason, names, count = profile(*args)
    assert reason is None and names and count > 0, (reason, names, count)
    try:
        profile(proof, data, image[:32], None)
    except ValueError as exc:
        assert 'truncated' in str(exc)
    else:
        raise AssertionError('truncated image must fail')

    files, _ = runpy.run_path(str(here.parent/'M7-replay/retained.py'))['objects'](proof)
    owner = names[-1].split('::')[0]
    obj = files[owner]/(owner+'.rto')
    # In this test profile the caller has one or more BL fixups, immediately
    # following the B fixup for stack overflow. Change the first BL tag.
    raw = obj.read_bytes()
    stack = bytes([20, 0, 0, 0, 8, 3, 1])
    match = next(i for i in range(len(raw)-13) if raw.startswith(stack, i)
                 and raw[i-1] > 1 and raw[i+11:i+13] == bytes([8, 0]))
    original = Path.read_bytes
    for offset, expected in [(match+11, "direct Branch26"), (match+1, "stack check")]:
        bad = bytearray(raw)
        bad[offset] ^= 1
        with patch.object(Path, 'read_bytes', lambda p: bytes(bad) if p == obj else original(p)):
            reason = api['limitation'](*args)
            assert expected in reason
    # An invalid BL byte offset is still in-profile, so the proof must run.
    bad = bytearray(raw)
    bad[match+7] ^= 1
    with patch.object(Path, 'read_bytes', lambda p: bytes(bad) if p == obj else original(p)):
        assert api['limitation'](*args) is None
    print(exe.name, len(names), 'functions,', count, 'objects, preflight controls passed')


if __name__ == '__main__':
    for argument in sys.argv[1:]:
        test(Path(argument).resolve())
