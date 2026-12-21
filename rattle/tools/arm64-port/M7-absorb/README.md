# Typed MIR absorption

Run `ANTT=/path/to/antt python3 -B check.py` to check the general proof.
Add `--mir /path/to/all.mir` for packed MIR from the
[M6-lookup fixture](../M6-lookup/source.rt). The driver does not invoke
the compiler. Each proof pass runs with a single worker and no cache.

For both u32 and u64, the two rules are `x & (x | y) → x` and
`x | (x & y) → x`. Both operands are copies of initialized parameters.
Local 3 receives the inner result and local 2 receives the outer result.
The replacement copies parameter 0 to local 2 and removes the temporary.
Both bodies return local 2.

* The arithmetic proof applies the native bit absorption laws to
  RattleLanguage.binary_value. Both intermediate results fit their type.
* The statement proof uses RattleDenotation.run_body and run_function.
  It checks reads, assignments, type layouts and the return. The body
  produces a pure result with no calls, faults or observable effects.
* The four tree theorems establish equality of upstream denotation for
  all in-range inputs. They preserve the function prologue, entry checks
  and return obligations, including any shared failure at entry.
* With a packed fixture the driver runs the actual lookup guard and
  translates both functions into upstream syntax records. The checker
  specializes each theorem to those records. The replacement must also
  match the independently lowered return function byte for byte.

The packed tests reject unrelated cases and require type mismatches for
altered claims, including an inserted abort and a changed parameter read.
The proof applies only to the indicated bodies and signatures. It assumes
Python extraction and translation of the packed syntax. It does not
establish whole-program substitution or resource usage.

## ARM64 absorption return path

Use `--object /path/to/native.o` for the M6 absorption object containing
`app::keep_and32`, `app::keep_or32` and the two 64-bit counterparts.
Both options can be used in one invocation. Without an object the checker
uses explicit instruction constants. The encoding proof checks these
against the bootstrap ARM64 assembler.

The [selector](../M6-o3/select.rt) returns MOV W0,W0 or MOV X0,X0 and RET.
The [adapter](../M6-abi/adapter.rt) replaces this RET with B +4, moves the
result to X6 and emits MOV SP,X29, LDP X29,X30,[SP],#16 and RET.
The object test extracts these six words at offset 28. Each word is
mutated independently in the negative pass.

`Native` links the upstream run_function result to the final X6 for
arbitrary input registers interpreted modulo the MIR width. It therefore
requires no assumption about the high half of a u32 argument. The control
proof uses A64Steps for the branch and RET. DarwinMemory supplies the
readbacks of the saved register pair. The projected register proof also
preserves X1–X28 except X6 and restores the caller's FP and LR.

This models the successful path after the stack guard. It assumes that
X29 points to an aligned accessible frame containing the saved pair,
argument registers still contain the parameters and the six instructions
are fetched unchanged. The model specializes the two moves and fixed
stack exit to their checked encodings. It does not verify the overflow
path, the selector's MIR matcher, symbol extraction, linkage or hardware.
