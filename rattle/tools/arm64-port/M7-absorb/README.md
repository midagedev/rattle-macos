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
establish whole-program substitution, resource usage or ARM64 codegen.
