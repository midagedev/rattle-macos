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
compares the proof and compilation inputs before selecting the statement
lists. Omit the flag to use the recorded byte fixtures. The Python extraction
of these byte ranges is trusted. The upstream parser is total even on
malformed input. Equality to a typed result does not establish that every
encoding of that result is canonical. This check does not prove the compiler
crates' implementation bodies or join the contracts to the executable proof.

The two `Reads` proofs consume all 31 caller and 23 callee statement bytes.
They recover a direct call to item `0xB9CAE8C7B1528F83` with U8 literal 41,
a strict U8 addition of 1, and the two return statements. Pass `--mutation`
to check that changing the expected argument to 42 fails at the caller
proof with the specific 42 versus 41 mismatch.
