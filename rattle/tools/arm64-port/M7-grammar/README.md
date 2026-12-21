# Check the generated MIR grammar on Apple Silicon

This is a separate native contracts check for the two statement lists used
in [M7-execution](../M7-execution). It needs a compatible native Rattle
compiler and an existing proved standard library from
[`rattle-prove`](../../prove/rattle-prove) on the same checkout.
Use a fresh work directory on a volume with room for the checked logic,
interfaces and contracts. Run from this directory with absolute paths.

```sh
python3 -B check.py --compiler "$RATTLE_BIN" \
  --logic "$CACHE/logic-$LOGIC_KEY" --std "$CACHE/crates/std-$STD_KEY" \
  --work "$TMPDIR/grammar-$$" --artifacts "$M7_PATH"
```

The logic directory must contain `sets`, `logic.hashes`, the generated call
table and `checked/`. The std directory's `std.object.words` must still name
its dependencies. The checker compares source hashes, copies the checked
logic privately and extends it with `compiler:front_logic`. It runs native
interface and contracts stages sequentially with one thread, using the
compiler crates from this checkout. It adds one module to a temporary copy
of the MIR spec root. Rattle generates `Rattle.mir.types` from the actual
MIR crate during contracts checking.

With `--artifacts`, the [MIR boundary checker](../M7-mir-step/boundary.py)
compares the proof and compilation inputs and supplies two complete function
payloads. `Grammar.function` locates the packed bodies. The `boundaries` proof
checks the function parsers leave no remainder, both lists contain two
statements and their decoded body lengths are 31 and 23 bytes. The two
`Reads` proofs consume those bodies exactly. They recover a direct call to
item `0xB9CAE8C7B1528F83` with U8 literal 41, a strict U8 addition of 1,
and both returns.

[execution_source.py](execution_source.py) checks all 33 instruction words
from the executable against the shared layout model. It stages the concrete
CPU and fetch definitions from [Run.antt](../M7-execution/Run.antt), their
branch and flag definitions, and the existing MIR projections and evaluator
from [Payload.antt](../M7-mir-step/Payload.antt). It renames the comparison
overflow predicate to avoid a collision with the trap bytes. The native
`typed-agreement` theorem rewrites with both typed parser results. It checks
that their literals equal the execution proof's projections, and that strict
MIR evaluation agrees with X6 after 30 instructions at the fixed initial
state. It also checks the return PC and restored SP, FP and LR.

Omitting `--artifacts` selects recorded MIR fixtures and skips the machine
proof. Use `--mutation` to require rejection of a wrong literal and a shortened
statement frame. With artifacts this also tests a wrong MOVZ immediate in
the input to AnTT, after the Python instruction comparison.

Python still selects the two function records and reads the Mach-O text
section. The upstream parser is total even on malformed input. This result
is specific to the checked payloads and the static byte-addressed fetch in
`Run.antt`. It leaves general input validity, implementation bodies, loader
mapping, rebasing, runtime and hardware outside this theorem.
