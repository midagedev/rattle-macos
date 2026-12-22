# M7.1 and M7.4 ARM64 LSE operations

Run from this directory on Apple Silicon with Xcode command line tools, a
native Rattle compiler and AnTT. Set `RATTLE_BIN` and `ANTT` to their absolute
paths.

```sh
work=$(mktemp -d)
bash ../../rattle-mac/build.sh crates --self-link -o "$work/probe" && "$work/probe"
python3 -B check.py
```

The Rattle probe checks `memory::atomic` for LDCLR, LDEOR, LDSET, LDSMAX,
LDSMIN, LDUMAX, LDUMIN and SWP. Four widths, four combinations of acquire
and release bits and all three five-bit register fields give 4,194,304
encodings. Register 31 and overlaps count only as raw fields.
[M7-fetch-add](../M7-fetch-add/) covers addition.

AnTT checks field recovery, bit operations, signed ordering, the old value
returned, the new value stored, byte validity and preservation outside the
access. Two consecutive swaps of one location transfer the first source
to the second result if no write intervenes. The Python driver links 128
assembly wrappers with X0 as address, X1 as source and X2 as result. It
checks their words and specializes the proofs to the linked instructions.
The run admitted 274 declarations without holes and rejected all 18 named
negative controls.

The native C driver ran 2,106,752 comparisons, including every pair of byte
values and ten boundary values per operand for each wider variant. Four
threads also completed 20,000 SWPAL exchanges in total. Following returned
predecessors from the final token reconstructed a single chain back to
zero, visiting each token once in thread order.

The model assumes a successful, linearized access to naturally aligned,
accessible little-endian memory. The concurrent run checks one observed
history. Hardware atomicity, exceptions, compiler and toolchain correctness
and ordering between different locations remain outside this proof.
See [M7-rmw-sync](../M7-rmw-sync/) for synchronization assumptions.
