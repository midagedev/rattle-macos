# SPDX-License-Identifier: Apache-2.0
"""Omit identity scaling in experimental ARM64 address generation before layout."""


def stage(work):
    root = work/'tree/rattle'
    if ((root/'../.git').exists() or root.resolve() != root
            or str(root) not in (work/'tree.crates').read_text()):
        raise ValueError('expected an isolated, repathed archive')
    if (root/'build/compiler/cli/source-hash/src/lib.rt').exists():
        raise ValueError('stage before generating compiler_source')
    backend = root/'compiler/backend'

    def read(path):
        file = backend/path
        if file.resolve() != file:
            raise ValueError(f'unexpected staging symlink: {path}')
        return file.read_text()

    # native_bools is the existing per-function opt-in for native O3 emission.
    # The flag follows the active lane, never a recycled assembler buffer.
    base = 'codegen/baseline/src/'
    for file, anchors in [
        (base+'codegen.rt', ('pub(crate) native_bools: bool,', 'native_bools: false,')),
        (base+'function.rt', ('codegen.native_bools = scratch.native_bools;',)),
        (base+'scratch.rt', ('native_bools: false,',)),
        ('build/lanes/src/context.rt', ('native_bools: false,',)),
        ('build/lanes/src/pieces.rt', ('if context.native_bools { scratch.enable_native_bools(); }',)),
    ]:
        text = read(file)
        if any(text.count(a) != 1 for a in anchors):
            raise ValueError(f'review ARM64 selection context in {file}')
    for file, function in [('generate', 'mac_object'), ('steps', 'compile_mac_pieces')]:
        text = read(f'build/src/{file}.rt')
        on = 'context.native_bools = true;'
        if text.count(on) != 1 or on not in text.partition(f'fn {function}(')[2].split('\n}', 1)[0]:
            raise ValueError(f'review ARM64 mode guard in {file}')

    file = base+'place.rt'
    text = read(file)
    add = 'self.emit(Alu(AluOp::Add, base, Reg(Rcx)));'
    # IMUL sets the abstract flag state to Unknown. The following ADD always
    # writes fresh flags. Never skip the load for register or memory sources.
    for sequence in [
        f'self.load_scalar(Rcx, count)?;\n        self.emit(Imul(Rcx, size));\n        {add}',
        f'let element = self.scale_index(array)?;\n        {add}',
        'let stride = self.word(stride, Rdx);\n                self.emit(Imul(Rcx, stride));',
        'self.scale_index(',
    ]:
        if text.count(sequence) != 1:
            raise ValueError('review address-generation sequence')
    for name, spaces in [('size', 8), ('stride', 16)]:
        pad = ' ' * spaces
        emit = f'{pad}self.emit(Imul(Rcx, {name}));'
        if text.count(emit) != 1:
            raise ValueError(f'review {name} multiply')
        text = text.replace(emit, f'{pad}if !self.native_bools || !matches!({name}, Source::Imm(1)) {{\n'
                            + '    ' + emit + '\n' + pad + '}')
    (backend/file).write_text(text)
