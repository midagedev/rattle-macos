# SPDX-License-Identifier: Apache-2.0
"""Test mode and source guards in a disposable tree with no compiler build."""
from pathlib import Path
import runpy
import shutil
import tempfile

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[2]/'compiler/backend'
stage = runpy.run_path(str(HERE.parent/'M6-native/enable-stride.py'))['stage']


def check():
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        root = work/'tree/rattle'
        backend = root/'compiler/backend'
        source = backend/'codegen/baseline/src/place.rt'
        source.parent.mkdir(parents=True)
        shutil.copyfile(BACKEND/'codegen/baseline/src/place.rt', source)
        (work/'tree.crates').write_text(str(root))
        setup = {
            'codegen/baseline/src/codegen.rt': 'pub(crate) native_bools: bool,\nnative_bools: false,',
            'codegen/baseline/src/function.rt': 'codegen.native_bools = scratch.native_bools;',
            'codegen/baseline/src/scratch.rt': 'native_bools: false,',
            'build/lanes/src/context.rt': 'native_bools: false,',
            'build/lanes/src/pieces.rt': 'if context.native_bools { scratch.enable_native_bools(); }',
            'build/src/steps.rt': 'fn compile_mac_pieces() { context.native_bools = true;\n}',
            'build/src/generate.rt': 'fn mac_object() { context.native_bools = true;\n}',
        }
        for file, value in setup.items():
            dst = backend/file
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(value)

        def reject():
            before = source.read_bytes()
            try:
                stage(work)
            except ValueError:
                if before != source.read_bytes():
                    raise ValueError('partial staging')
                return
            raise ValueError('missing staging refusal')

        for file, value in setup.items():
            (backend/file).write_text('')
            reject()
            (backend/file).write_text(value)
        original = source.read_text()
        source.write_text(original.replace('AluOp::Add, base, Reg(Rcx)', 'AluOp::Sub, base, Reg(Rcx)'))
        reject()
        source.write_text(original)
        stage(work)
        if source.read_text().count('if !self.native_bools || !matches!(') != 2:
            raise ValueError('missing unit stride guards')
        reject()
    print('Guarded staging and nine refusals passed')


if __name__ == '__main__':
    check()
