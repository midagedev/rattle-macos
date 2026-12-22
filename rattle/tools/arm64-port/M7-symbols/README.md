# M7.5 and M7.8 binding a function name to a linked PC

[Symbols.antt](Symbols.antt) checks the full Mach-O byte image staged by
[M7-validate](../M7-validate/). The checker uses no output from `nm`.
[symbols.py](symbols.py) reads the input to propose an address and a
zero-based nlist index. AnTT checks both against the same image used
for instruction fetch.

## Scope

The admitted layout is the native Rattle linker's 64-bit ARM64 executable.
The machine proof validates its header, command extent, first __TEXT
section and its mapping. The symbol proof additionally checks that
__PAGEZERO has no sections, so __text has ordinal 1. It walks all load
commands by cmdsize, requires exactly one LC_SYMTAB at the seventh command
and checks its 24-byte size. The symbol and string tables must be ordered,
fit in __LINKEDIT and end before the LC_CODE_SIGNATURE payload.

For each requested name the checker reads the nlist_64 row at symoff +
16 times the candidate index. It checks n_type is N_SECT with or without
N_EXT, n_sect is 1 and n_value is the requested aligned PC with room for
an instruction inside __text. It checks a nonzero in-bounds n_strx, all
name bytes and a trailing NUL within the string table. Embedded NULs and
empty names are excluded.

A complete scan compares the requested name with every row, including
undefined symbols. The `uniqueness` theorem proves that any matching row
is the candidate. The `samePC` theorem proves equality of the addresses
in any two certificates with the same spelling. Other spellings may
alias an address. This is a lookup result, not a loader or code-signature
implementation. Staging the bytes, signature verification, the association
with a verdict, and loading the checked image remain separate obligations.

## API

Copy the module into the staged Validate project as `src/Symbols.antt`.
Import `Named`, `certify`, `thunkName` and `overflowName` from
`Validate.Symbols`. The term `certify name pc row refl` proves
`Named name pc` when the checker succeeds. Use `thunkName path` to join
a list of byte segments with `::` and append `.thunk`. The runtime
`overflowName` spells `_overflow` directly.

In Python, `symbols(binary)[name]` supplies the pair `(pc, row)`.
`certificate(label, name, pc, row)` emits the proof obligation as source.
AnTT must accept that source before using the result.

## Regression

Use an absolute `ANTT` path on macOS and a proved executable with the
adjacent build directory retained by the proof driver. Pass MIR names
without the suffix. The checker includes `_overflow` automatically.

```sh
python3 -B check.py /path/to/trace/p mylib::next
python3 -B check.py /path/to/other/p mylib::small mylib::medium mylib::high mylib::limit
```

The driver verifies the original signature, stages the image and checks
the name and path certificates. It then proves `accepted ≡ false` for
changed claims and corrupted image copies. Each corruption is staged
after signature verification so rejection depends on the symbol checks.
