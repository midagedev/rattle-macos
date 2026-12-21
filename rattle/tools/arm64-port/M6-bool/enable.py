# SPDX-License-Identifier: Apache-2.0
"""Stage full-width Boolean materialization for the native O3 archive only."""


def enable(backend):
    # Enable at the one unproved Mach-O entry point. Each parallel lane gets
    # the value through its private compilation scratch. No process state.
    patches = {}

    def change(file, before, after):
        path = backend / file
        text = patches.get(path)
        if text is None:
            text = path.read_text()
        if text.count(before) != 1:
            raise ValueError((file, before))
        patches[path] = text.replace(before, after)

    generate = "build/src/generate.rt"
    anchor = "    let generator = Generator::Baseline;"
    if anchor not in (backend/generate).read_text().split("fn mac_object(", 1)[1]:
        raise ValueError("expected the staged Mach-O O3 path")
    change(generate, anchor, "    context.native_bools = true;\n" + anchor)
    context = "build/lanes/src/context.rt"
    change(context, "pub struct Context {", "pub struct Context {\n    pub native_bools: bool,")
    change(context, "        headers: HashMap::new(),", "        native_bools: false,\n        headers: HashMap::new(),")
    anchor = "    let (mut all, mut scratch) = (Vec::new(), Scratch::with_copies(context.copies.clone()));"
    change("build/lanes/src/pieces.rt", anchor, anchor + """
    if context.native_bools { scratch.enable_native_bools(); }""")
    change("codegen/src/define.rt", "impl Scratch {", """impl Scratch {
    pub fn enable_native_bools(&mut self) {
        self.x64.native_bools = true;
    }
""")
    base = "codegen/baseline/src/"
    change(base+"scratch.rt", "pub struct Scratch {", "pub struct Scratch {\n    pub native_bools: bool,")
    change(base+"scratch.rt", "            buffers: None,", "            native_bools: false,\n            buffers: None,")
    # Assembler buffers are recycled. Keep policy on the per-function code
    # generator, including its nested witness scopes, instead of the buffers.
    change(base+"codegen.rt", "    pub(crate) asm: Assembler,", """    pub(crate) native_bools: bool,
    pub(crate) asm: Assembler,""")
    change(base+"codegen.rt", "        Ok(Codegen {", "        Ok(Codegen {\n            native_bools: false,")
    change(base+"scopes/witness.rt", "        let inner = Codegen {", """        let inner = Codegen {
            native_bools: self.native_bools,""")
    anchor = "    codegen.repr(function.result);"
    change(base+"function.rt", anchor, anchor + "\n    codegen.native_bools = scratch.native_bools;")
    anchor = """        self.emit(Set(condition, Rax));
        self.emit(ZeroExtend(Rax, Width::Bits8));"""
    change(base+"number/scalar.rt", anchor, """        if self.native_bools {
            self.asm.native_bool(condition);
            return;
        }
""" + anchor)
    # Other Set uses require the old high bytes. Resolve any carry/parity
    # adjustment through precisely the same Flags API as the byte emitter.
    change("arm64/assembler/src/assembler.rt", "impl Assembler {", """impl Assembler {
    pub fn native_bool(&mut self, condition: crate::instruction::Condition) {
        let c = self.flags.condition(&mut self.bytes, condition);
        self.put(data::cset(Size::W, encode::number(Register::Rax), c));
    }
""")
    for path, text in patches.items():
        path.write_text(text)
