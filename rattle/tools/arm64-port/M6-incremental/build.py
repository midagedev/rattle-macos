# SPDX-License-Identifier: Apache-2.0
"""Compile just the driver client against a retained release work directory."""
from pathlib import Path
import hashlib
import json
import shlex
import subprocess
import sys


def build(release, store, work):
    work.mkdir(parents=True, exist_ok=True)
    meta = json.loads((release/'last-build.json').read_text())
    compiler = Path(meta['stage1'])
    if hashlib.sha256(compiler.read_bytes()).hexdigest() != meta['stage1_sha256']:
        raise ValueError('stage1 changed')
    paths = {c['crate']: store/'crates'/c['crate']/c['key']/c['crate'] for c in meta['crates']}
    deps = {name: rest for name, _, *rest in
            (row.split() for row in (release/'tree.crates').read_text().splitlines())}
    direct = 'core driver engine files limits pool std'.split()
    objects = {}

    def visit(name):
        if name not in objects:
            for dep in deps[name]:
                visit(dep)
            objects[name] = paths[name].with_suffix('.object')

    inputs = []
    for name in direct:
        visit(name)
        for flag in ('interface', 'codegen-interface'):
            inputs.extend(['--'+flag, paths[name].with_suffix('.'+flag)])
    flags = ['--library-crates', 'core,os,access,heap,global,alloc,std',
             '--target', 'aarch64-macos', '--crate-name', 'probe', '--output']
    src = Path(__file__).resolve().with_name('probe.rt')
    subprocess.run([compiler, 'object', '--baseline', *flags, 'probe.object', *inputs, src],
                   cwd=work, check=True)
    subprocess.run([compiler, 'link', '--unproved', *flags, 'probe.o', *objects.values(),
                    'probe.object'], cwd=work, check=True)
    cc = shlex.split((release/'cc.cmd').read_text())
    cc[cc.index('-o')+1] = 'probe'
    cc[cc.index(str(release/'out/rattle.o'))] = 'probe.o'
    subprocess.run(cc, cwd=work, check=True)


if __name__ == '__main__':
    build(*(Path(p).resolve() for p in sys.argv[1:]))
