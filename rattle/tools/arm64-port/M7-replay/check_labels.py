# SPDX-License-Identifier: Apache-2.0
"""AnTT controls for canonical label lengths and long spans in the real directory."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

import replay
from retained import Unit, PORT
from boundary import checksum, item_id
from check_replay import directory, pages_source, stage_directory
from checksum_source import validator_source


def u32(n):
    return n.to_bytes(4, 'little')


def wire(path, body):
    name = b'::'.join(path)
    count = bytes([len(name)]) if len(name) < 255 else b'\xff' + u32(len(name))
    return item_id(name) + count + name + u32(len(body)) + body


def stage(src):
    # Function 1's 0xff tag is the last byte on a page, and function
    # 2's unaligned body and the declaration's name each span >2 pages.
    paths = [[b'a', bytes([letter]) * (size - 3)] for letter, size in
             zip(b'bcde', (254, 255, 256, 3119))]
    bodies = [bytes((i * 73 + i // 1024) % 251 for i in range(size))
              for size in (734, 21, 4097, 2048)]
    # A self-contained record inside opaque body bytes. Its label is 254
    # bytes, with a redundant long prefix but otherwise exact boundaries.
    sample = wire(paths[0], b'xyz')
    malformed = sample[:8] + b'\xff' + u32(254) + sample[9:]
    bodies[0] = malformed + bodies[0][len(malformed):]
    records = [wire(path, body) for path, body in zip(paths, bodies)]
    unit = b'\3' + b''.join(records[:3]) + b'\1' + records[3]
    hints = bytes([1]) + (9).to_bytes(8, 'little') + b'\0' + checksum(b'\0') + bytes(8)
    data = u32(128) + records[0][:8] + b'\1' + unit + hints
    data += checksum(data)
    groups, index = directory(data)
    if data[1023:1028] != b'\xff' + u32(255):
        raise ValueError('bad boundary fixture')
    (src / 'Pages.antt').write_text(pages_source(data))
    (src / 'Integrity.antt').write_text(validator_source())
    modules = replay.stage(src, None, data, groups, units=[Unit(Path('fixture.typing'), 0, unit)])
    (src / 'Lookup.antt').write_bytes((PORT / 'M7-resolve/Lookup.antt').read_bytes())
    names = ['Pages', 'Directory', 'Integrity', 'Lookup', *modules]
    text = ''.join(f'pub mod {name}\n' for name in names) + f"""from Validate.Directory use Groups, complete, named, label-size, body, same, records
from Validate.Integrity use checksum-ok, verified-sum
from Rattle.base.specs.Item use child_id
from Validate.Replay use backed, backed-ok
from Validate.ReplayScan use record-size
from Prim.Native.Nat use ℕ
from RattleLanguage.Syntax use Function
from RattleDenotation.Program use Program
from Validate.Lookup use bundle, resolved
from std.Option use some
from std.List use List, [], ◌∷◌
from std.Path use ◌≡◌, refl
from std.Bool use true, false

abbrev pub groups : Groups
groups = {groups}

pub verified-index : complete groups ≡ true
verified-index = refl

pub proved-replay : backed groups ≡ true
proved-replay = backed-ok verified-index

pub sums : checksum-ok ≡ true
sums = verified-sum
"""
    for i, (path, body, record) in enumerate(zip(paths, bodies, records)):
        at = index[record[:8]][2]
        width = len(b'::'.join(path))
        components = replay.listing(replay.listing(p) for p in path)
        text += f"""
pub length-{i} : label-size {at} ≡ {width}
length-{i} = refl
pub name-{i} : named {at} {components} ≡ true
unfolding child_id
name-{i} = refl
abbrev pub expected-{i} : List ℕ
expected-{i} = {replay.listing(body)}
pub bytes-{i} : same (body {at}) expected-{i} ≡ true
bytes-{i} = refl
"""
    start = index[records[0][:8]][3]
    long_id = int.from_bytes(records[2][:8], 'little')
    long_at = index[records[2][:8]][2]
    text += f"""
pub long-function : (decode : List ℕ → Function) (base : Program) →
    (bundle decode base groups).functions {long_id} ≡ some (decode expected-2)
long-function decode base =
    resolved decode base groups {long_id} {long_at} (decode expected-2) verified-index refl refl refl

pub refuse-directory : records {start} {start + len(malformed)} [ {start} ] ≡ false
refuse-directory = refl

pub refuse-long-form : record-size {replay.blocks(malformed)} 0 ≡ 0
refuse-long-form = refl
"""
    (src / 'Lib.antt').write_text(text)
    return data, index[records[2][:8]][3]


def run(src, module, reject=None):
    cmd = [os.environ.get('ANTT', 'antt'), 'check', '--no-cache', '-j', '1',
           '--step-limit', '10000000', '--no-advice', f'src/{module}.antt']
    p = subprocess.run(cmd, cwd=src.parent, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if reject is None:
        if p.returncode == 0:
            print(p.stdout, end='', flush=True)
            return
    elif p.returncode == 1 and any('TypeMismatch:' in line and f'in `{reject}`' in line
                                   for line in p.stdout.splitlines()):
        print(f'Rejected at {reject}', flush=True)
        return
    raise RuntimeError(p.stdout[:1400])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path, help='retained M7-validate --work project')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / 'src'
        src.mkdir()
        stage_directory(args.project, src)
        data, pos = stage(src)
        run(src, 'Lib')
        for offset in (1024, pos + 4096):
            damaged = bytearray(data)
            damaged[offset] ^= 1
            damaged[-8:] = checksum(damaged[:-8])
            (src / 'Pages.antt').write_text(pages_source(damaged))
            run(src, 'Replay', 'checked-0')


if __name__ == '__main__':
    main()
