# SPDX-License-Identifier: Apache-2.0
"""Extend the staged byte-stride rule to small, positive powers of two."""
from textwrap import indent


def stage(work):
    root = work/'tree/rattle'
    if ((root/'../.git').exists() or root.resolve() != root
            or str(root) not in (work/'tree.crates').read_text()):
        raise ValueError('expected an isolated, repathed archive')
    if (root/'build/compiler/cli/source-hash/src/lib.rt').exists():
        raise ValueError('stage before generating compiler_source')
    path = root/'compiler/backend/codegen/baseline/src/place.rt'
    if path.resolve() != path:
        raise ValueError('unexpected source symlink')
    text = path.read_text()
    add = 'self.emit(Alu(AluOp::Add, base, Reg(Rcx)));'
    if (text.count('self.scale_index(') != 1 or
            text.count(f'let element = self.scale_index(array)?;\n        {add}') != 1):
        raise ValueError('review array address flags')

    # ShiftImm(Shl) and Imul each leave the assembler flags Unknown.
    # The original ADDS then establishes NZCV from the scaled offset.
    arms = '\n'.join(f'        Source::Imm({1 << k}) => self.emit(ShiftImm(assembler::ShiftOp::Shl, Rcx, {k})),'
                     for k in range(1, 8))
    for name, spaces in [('size', 8), ('stride', 16)]:
        pad = ' ' * spaces
        mul = f'self.emit(Imul(Rcx, {name}));'
        old = indent(f'''if !self.native_bools || !matches!({name}, Source::Imm(1)) {{
    {mul}
}}''', pad)
        before = 'self.load_scalar(Rcx, count)?;' if name == 'size' else 'let stride = self.word(stride, Rdx);'
        after = add if name == 'size' else 'Ok(known(self.layouts().element(shape)))'
        if text.count(old) != 1 or text.count(f'{before}\n{old}\n{pad}{after}') != 1:
            raise ValueError(f'expected guarded unit stride before scaling {name}')
        new = indent(f'''if self.native_bools {{
    match {name} {{
        Source::Imm(1) => {{}}
{arms}
        _ => {{ {mul} }}
    }}
}} else {{
    {mul}
}}''', pad)
        text = text.replace(old, new)
    path.write_text(text)
