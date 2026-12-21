# Replacing a power-of-two address multiply with LSL

Run on Apple Silicon with Xcode command line tools.

```sh
ANTT=/path/to/antt python3 -B check.py [--before LINKED_EXECUTABLE]
```

For each k from 1 through 7 and base and destination independently
in X0 and X1, compare these sequences.

```asm
mov  x17, #(1 << k)
mul  x3, x3, x17
adds xd, xb, x3

lsl  x3, x3, #k
adds xd, xb, x3
```

The AnTT arithmetic lemma proves, for any k below 64, that multiplying
the low 64−k bits by 2^k gives the low half of the full product.
The sequence proof specializes UBFM to its wrapping LSL form and uses
[M7-stride](../M7-stride/) semantics. It checks the register fields,
immediates and result, including X3, NZCV, all registers except X17
and the distinct fall-through advances of 12 and 8 bytes. This is
low-half machine arithmetic. It establishes no pointer bounds or
permission to ignore checked source-language overflow.

Apple's assembler supplies the exact words for 28 AnTT instances and
the native execution fixtures. The LSL words must agree with the
[M6 regression checker](../M6-stride-power/check.py). Mutations target
the constant, multiplier register, base, UBFM width or flags.

The optional linked-image check identifies exact triples only. It rejects
direct branches into their interiors and follows both conditional edges
until a full X17 overwrite, return or trap. Later triples are treated as
already replaced. It checks the continuation of each direct call, assuming
the callee does not consume IP1 as an argument and callers do not observe
it as a return value. It trusts Apple's disassembly for ordinary operands.
Unknown instructions and possible scratch reads are rejected.

The image check is separate from AnTT. It assumes immutable text, normal
returns, no asynchronous register inspection, and no indirect entry into
the middle of a triple. Correct selection, relocation and preservation of
these conditions in the new executable remain separate obligations.
