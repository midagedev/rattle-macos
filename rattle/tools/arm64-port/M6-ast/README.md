# How much syntax repeats inside different Rattle functions?

Run from this directory with a native Rattle compiler and the Apple tools.

```sh
work=$(mktemp -d)
python3 -B build.py "$RATTLE_BIN" "$work/probe"
python3 -B test.py "$work/probe"
python3 -B measure.py "$work/probe" ../../../compiler/backend/arm64/*/src \
  ../../../compiler/syntax/src ../../../compiler/mir/src
```

On 2026-12-21 the Rattle parser returned 1,317 function bodies from 83
files, with 52,608 nodes excluding Absent. Each entry is the percentage
of nodes covered by a subtree seen in a previous body, in sorted file
order. The first occurrence earns no credit. We take the outermost
match and skip its descendants, so nested matches never double count.

| Minimum nodes | Exact syntax | Ignore numbers | Consistent slots | Ignore names and numbers |
|---|---:|---:|---:|---:|
| 8 | 6.42% | 7.32% | 31.59% | 33.11% |
| 32 | 0.12% | 0.18% | 3.36% | 3.56% |

At eight nodes, consistent slots covered 3,099 nodes in whole bodies
and another 13,519 in smaller fragments. The index interns tuples of
parser forms, token kinds, token bytes and ordered child IDs using full
key equality. Slots additionally compare the first-occurrence pattern
of identifier and number spellings within a subtree. Thus x+x matches
y+y but not y+z. The numeric tags follow syntax's Form and TokenKind
declarations. Rebuild and run the fixture when the parser changes.

These are candidate matches in parsed source before expansion and type
checking. Names include calls, fields and types. Equal spelling cannot
resolve shadowing. Source positions, signatures and enclosing contracts
are outside the key. Recheck resolved types, effects, aliasing, traps and
target constraints before reusing any result. See the [guarded arithmetic
template](../M7-reuse/) for a narrower example. No compiler cache or
performance improvement is implied.

## Cross-check an expression against emitted MIR

After [MIR extraction](../M6-reuse/), run
`python3 -B bridge.py "$work/probe" /path/to/arm64_encode.mir`.
The source probe locates the bodies of `arith` and `split_arith` by
signature and byte span in [imm.rt](../../../compiler/backend/arm64/encode/src/imm.rt).
Each contains one matching subtree for `0x1000 | (value >> 12) as u32`.
The driver reconstructs a strict u64 shift with i32 count, a u32 cast
and a u32 OR. It requires exactly one equal typed def-use tree in each
named MIR function. Twelve altered AST inputs must fail to match.

This is a structural cross-check for two known single-argument bodies.
The source positions come from the parser. The packed statements do
not carry that expression's source span. Uniqueness within the named
body does not prove provenance, identical control flow, or equality of
the functions. A general map would record the originating expression
IDs as lowering emits statements and preserve those IDs through rewrites.
