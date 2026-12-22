# M7.8 · From a direct MIR call to its returned value

The example calls `mylib::next(41)` from `app::main` and returns 42.
This check uses the upstream [function semantics](../../../logic/semantics/denotation/src/Denotation.antt)
for both functions, including local reads, assignments and return type checks.

## Fast check

Run `ANTT=/path/to/antt python3 -B test_dispatch.py` from this directory.
The fixed call proof works for arbitrary caller and callee contexts and
trailing local types. Six mutations change the target, literal, addition,
returned locals or expected value. Twelve more change constants,
operations, argument order, parameter types and locals in arithmetic leaves.
Four further checks change the generic caller’s target, literal, destination
and return local. Each must fail at its own theorem.

[Dispatch.antt](src/Dispatch.antt) checks three equations.

1. Running the caller yields an open call to item `0xB9CAE8C7B1528F83`
   with argument `41u8`, empty generic arguments, expected result type
   `u8` and a continuation that writes local 0 before returning it.
2. Running the callee with that argument yields a pure `42u8` after
   strict addition and assignment to local 1.
3. Binding this callee tree to that continuation yields a pure `42u8`.

## Native parser and image

Use the [M7-grammar prerequisites](../M7-grammar/) and a fresh work directory.

```sh
python3 -B check.py --compiler "$RATTLE_BIN" \
  --logic "$CACHE/logic-$LOGIC_KEY" --std "$CACHE/crates/std-$STD_KEY" \
  --work "$TMPDIR/denotation-$$" --artifacts "$M7_PATH"
```

The script extends the temporary native MIR spec with the same standalone
proof. [Decoded.antt](Decoded.antt) applies the upstream
[`function_of`](../../../compiler/mir/specs/Items.antt) to both parser
outputs and checks the complete language functions. Only the unused local
types are left as parameters, taken from each actual decoded function.
Omitting `--artifacts` stops here with the recorded packed functions.

With artifacts, [ImageResult.antt](ImageResult.antt) requires successful
verdict selection and a successful checked image result. The theorem
`executed-call` instantiates all three equations on those selected bytes
with the value from X6 after the 30-step trace. The final `named-execution`
also requires the caller, callee and trap symbols at the checked sites. The original grammar
checks remain in place. Pass `--mutation` for the grammar tests and
two additional attempts to substitute an incorrect width or a changed
literal high byte.

## Strict unsigned addition and subtraction

[Leaves.antt](src/Leaves.antt) uses the low eight bits of X0. The more
general [Wide.antt](src/Wide.antt) accepts normalized operands and proves
the same function semantics for unsigned 8-, 16-, 32- and 64-bit lanes.
For all in-range operands, if upstream `int_binary` returns a value then
`run_function` returns that same value. An absent result gives a fault
tree. This second case is a statement about MIR, not the CPU trap path.

[Packed.antt](Packed.antt) checks the exact byte template shared with
[M7-validate](../M7-validate/Bridge.antt). [WideDecoded.antt](WideDecoded.antt)
checks [wide-packed](WidePacked.antt) at tags 0–3 for both operations.
Each function is 56 bytes and the full parser must leave no remainder.
The symbolic constant is stored in eight little-endian bytes. The decoder
uses the upstream `from_le_bytes-to_le_bytes` theorem for the full u64
field. The evaluation theorems additionally require that the constant
and input fit the selected lane. A particular artifact must still be
shown to have the claimed bytes, operation, width and constant.

[Binary.antt](src/Binary.antt) handles the two-parameter version with
independent operand bounds. [BinaryDecoded.antt](BinaryDecoded.antt)
checks the shared [49-byte template](BinaryPacked.antt) for both operators
at all four widths. The proof requires Copy 0 followed by Copy 1 and
returns local 2. Neither subtraction nor its fault check permits swapping
the operands.

## Parameterized caller

[Call.antt](src/Call.antt) checks an arbitrary literal byte and direct
64-bit callee ID. [CallerDecoded.antt](CallerDecoded.antt) parses the
[58-byte caller](CallerPacked.antt) and composes it with the strict byte
addition or subtraction leaf. For every literal and constant below 256,
the invocation, argument and result type must match. A successful result
passes through the caller's local 0. A failed calculation propagates a
fault through the continuation. The application of these theorems to a
specific program must associate the ID with the selected callee.

## Scope

The image result covers one direct, non-generic call at this input. It supplies
the selected library function for the open call. It does not prove a
global function resolver, frame reservation, general recursive dispatch,
the compiler, or the physical loader. The artifact and machine assumptions
from M7-grammar still apply.
