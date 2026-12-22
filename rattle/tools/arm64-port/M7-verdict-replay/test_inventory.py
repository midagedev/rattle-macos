# SPDX-License-Identifier: Apache-2.0
"""Fail-closed controls on an actual retained matrix without launching a compiler."""
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import replay_verdict as rv
from verdict_inventory import audit
from verdict_dependencies import read_modules


def reject(message, call, *args):
    try:
        call(*args)
    except ValueError as err:
        if message not in str(err):
            raise
        print('Rejected', message)
        return
    raise AssertionError('accepted ' + message)


def main(verdict):
    checker = os.environ.get('ANTT', 'antt')
    units = rv.load(verdict.parent)
    cache = verdict.with_name(verdict.name + '.cache')
    retained = rv.snapshot(verdict, units, checker, True)
    assert sum(k.endswith('-contract') for k in retained.tags) == 79
    assert sum('.function-' in k and k.startswith('Quoted-') for k in retained.tags) == 367
    reject('only one or two direct u8 calls supported', rv.snapshot, verdict, units, checker)
    modules = read_modules(sorted(cache.glob('*.oantt')), checker)
    reads = modules['Program']['reads']
    for prefix in ('Quoted-logical.function-', 'Rattle-compare-contracts.'):
        row = next(r for r in reads if r['kind'] == 'body' and r['name'].startswith(prefix))
        was = row['hash']
        row['hash'] = f'{int(was, 16) ^ 1:064x}'
        reject('stale ', audit, verdict, units, checker, modules)
        row['hash'] = was
    modules.pop('Quoted-logical')
    reject('missing generated quotation', audit, verdict, units, checker, modules)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        fake = root / 'fresh.mir'
        # Simulate a successful subprocess which silently produced nothing.
        with patch.object(rv, 'inputs', return_value={}), patch.object(rv, 'run', return_value=fake):
            reject('missing or empty verdict MIR', rv.verify_inventory, verdict, '/usr/bin/true',
                   root, checker, root)
            fake.write_bytes(retained.mir)
            reject('missing verdict Program module', rv.verify_inventory, verdict, '/usr/bin/true',
                   root, checker, root)
        report = root / 'result.json'
        try:
            rv.publish(report, {'broken': object()})
        except TypeError:
            pass
        assert not report.exists()
        rv.publish(report, {'ok': True})
        try:
            rv.publish(report, {})
        except FileExistsError:
            pass
        else:
            raise AssertionError('overwrote an existing report')
        assert json.loads(report.read_text()) == {'ok': True}
    print('Checked complete, exclusive report publication')


if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve())
