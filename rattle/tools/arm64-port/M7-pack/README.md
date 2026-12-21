# ARM64 byte packing and unpacking

From tools/arm64-port with ANTT set to the native checker, run

```sh
python3 -B M7-pack/check.py
python3 -B M6-native/packing.py "$NATIVE_BIN" --candidate "$MIR_BIN" --work "$WORK"
python3 -B M6-pack-guards/check.py --candidate "$WORK/candidate.o" --native "$WORK/native.o"
python3 -B M7-pack/check.py "$WORK/native.o"
python3 -B M7-pack/check.py "$WORK/native.o" "$WORK/candidate.o"
```

The first command checks how source-byte tags propagate through OR,
byte-aligned shifts and stack transfers. A zero tag means the value is zero.
A single set bit identifies the source byte. Unknown bytes start with all
bits set. A merge cannot turn two distinct sources into one.

Use a fresh WORK directory. NATIVE_BIN is the experimental native O3
compiler and MIR_BIN is a separate MIR-only build. The single-object proof
checks the replacement words for six functions in the M6 packing fixture.
The two-object proof also needs the same fixture compiled through
the whole-program pipeline **before** late selection. An ordinary baseline
build can have a different stack layout and is unsuitable for this replay.
The two objects can have different branch distances. Each overflow branch
must resolve to the trap or carry the exact overflow relocation and zero
addend. Frame sizes must agree.

The replay builds expressions for each observable byte in the original
straight-line bodies. AnTT checks 40 equalities against the replacement
operations for arbitrary input bytes, including the upper four zero bytes
of each unpacked u32. Padding in a four-byte array is unspecified.
The independent [bit-level check](../M6-pack-guards/) also checks dependencies
and the guard. The duplicate-byte fallback is tested by that suite.

The Python instruction decoder, symbol and relocation extraction, correspondence
between the byte model and ARM64, and ABI assumptions about scratch registers,
private stack memory and padding remain trusted. These checks do not establish
a general correctness theorem for MIR lowering or the selector.
