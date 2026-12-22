# Rattle object call relocation

Run on a retained signed direct-call output from the M7 validator.

```sh
ANTT=/path/to/antt nice -n 10 python3 -B check.py /path/to/p --mutations
```

The same input checks as M7-validate apply. The two object paths come from
`p.build/prove/objects.tsv`. The helper `render(proof, top, child)` returns
ObjectA, ObjectB and ObjectCall sources for the portable validator namespace
after entrypoint staging has populated `top['leaf_words']`.

AnTT checks the proposed short-name Function/Code slices byte for byte.
Each includes the declaration, its opaque interface, all instruction words,
four zero bytes and the complete compact relocation list. The caller has
Branch26 to Runtime.Overflow and Branch26 to Function, the leaf only the
former. Field 8 follows the actual ARM64 encoding in
`compiler/backend/object/src/relocation.rt`. See M7-relocation-format for
the independent tag tests. The x86 relocation format alone omits this tag.

The checked MIR path hashes identify both declarations. The verdict entry
ID and the direct FunctionRef ID at caller body offset 30 identify the
same pair. `resolved` takes the aligned slide and two destination bounds.
It certifies both thunk symbols and the overflow symbol in the signed
image, reapplies all three signed word displacements with the opcode bits
preserved, equates the resulting lists with both shifted fetches, and
decodes all three destinations under the slide. Entry grammar, unique
MIR directory membership, mapping bounds and instruction semantics are
separate obligations in M7-validate. Use its evidence on the same inputs.

The standalone checker uses `render_indexed(proof, top, child)` to add a
fourth module, ObjectIndex. Its theorem `indexed : Indexed` reconstructs
the boundary of each selected definition from the header version length,
12-byte compilation settings, outer listing footer, inner index footer,
and table of block lengths. It checks both complete index payloads,
including the exact import of the leaf from the caller (ID, name and
interface), and verifies that each indexed checksum matches the copy
stored at the end of the corresponding block. Each selected block must
match a four-definition batch byte for byte, including Recipe, empty
Thunk, Function and Descriptors. Only short Function/Recipe imports and
a leaf without imports are supported. The earlier three-module API alone
treats the two Function offsets as supplied witnesses.

The checker trusts file acquisition and manifest selection. It compares
stored checksums without recomputing them and leaves the unrelated batch
contents, listing, version metadata and compiler settings semantics
outside the theorem. It does not prove the
linker implementation or that these were historically the linker inputs.
The test uses the portable AnTT checker with one worker. Mutations change
the object pages in a disposable project, leaving the input files intact.
