# M7.1 ARM64 floating-point immediates

From this directory on Apple Silicon, set `RATTLE_BIN` and `ANTT` to absolute
paths and install Xcode command line tools.

```sh
work=$(mktemp -d)
bash ../../rattle-mac/build.sh crates --self-link -o "$work/probe" && "$work/probe"
python3 -B check.py
```

The Rattle probe exercises `imm::float8` and `imm::float8_single` on every
combination of sign, exponent and high four fraction bits (73,728 cases).
For each encodable pattern it also sets each forbidden low fraction bit
individually (17,152 rejections). It checks `float::float_imm` against the
word template for both sizes, every immediate and every destination
(16,384 words).

AnTT proves both directions of the model. Every eight-bit immediate expands
to a valid input that compresses back to the same code. Every accepted IEEE
bit pattern expands back exactly after compression. The input predicates
exclude zero, subnormals, infinities and NaNs. These constants have a
four-bit fractional part and an unbiased exponent from −3 to 4, so their
numeric construction needs no rounding.

The native test assembles all 512 numeric literals and reads their linked
words with nm and otool. AnTT checks each against the template and expands
its immediate to the expected IEEE bits. Flipping each immediate bit in each
width gives 16 rejected results. All 522 positive declarations passed
without holes. Execution also checks the whole Q register after poisoning
its high bits. The executable comparison connects the model to the Rattle
implementation. The hardware, assembler, extraction tools and wrapper
remain trusted.
