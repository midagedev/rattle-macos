# M7.5 · Mach-O PAGE21 and PAGEOFF12

Run `ANTT=/absolute/path/to/antt python3 -B check.py` on Apple Silicon
with Xcode Command Line Tools and the [bootstrap mounts](../M7-branches/README.md).

The checker assembles ADRP and unshifted 64-bit ADD targeting an external
data symbol. It checks the two object relocations and placeholder words,
asks the Apple linker to resolve the pair, then checks the linked words
against the actual symbol addresses in AnTT. A native byte load through
the resulting address must return 42.

The ADD theorem covers registers X0 through X30 with identical source and
destination. It uses [split-imm](../M7-branches/src/Lib.antt) for ADRP
and checks the immediate ADD opcode, shift and registers. For every signed
21-bit page distance and common 4096-byte-aligned slide, the decoded pair
computes the slid target. The equation moves the sign correction to the
right to avoid truncated natural subtraction. Architectural pages here are
4096 bytes even on a Mac with a 16384-byte system page. Concrete cases
cover both signed page endpoints. Mutations use PC+4, change the register,
drop bit 11 of the offset or allow a half-page slide.

A second fixture links ADRP and a 64-bit unsigned-offset LDR. For any
eight-byte-aligned destination and ordinary X registers, `load-pair`
checks the opcode, base and result fields, bounds the encoded offset
to 0 through 511, and proves that scaling it by eight reconstructs the
byte offset and the slid effective address. The native load uses the last
aligned slot (4088) and returns the most significant byte of its 64-bit
payload. Additional mutations change the scale, weaken alignment and
swap the register fields.

This is address arithmetic over natural numbers. Execution assumes mapped,
representable addresses, correct symbol resolution, ordinary ADRP and ADD
semantics, and no intervention between the instructions. General Mach-O
parsing, the linker implementation, GOT indirection, relaxation and other
load/store relocations remain open.

## ADDEND crossing into the next page

The third fixture locates a symbol at byte 4092 and requests its address
plus 12 using a matched ADDEND before each PAGE21 and PAGEOFF12 record.
The target is byte 8 of the next page. The checker verifies both relocation
sites and addends, then passes the actual object placeholders, linked words,
PC and symbol address to `relocated`. A native byte load returns 42.

For an in-range adjusted target and a common page-aligned slide, the
theorem connects the two patches on zero-immediate ADRP and ADD to the
decoded address. It adds the same nonnegative signed-24-bit value to the
symbol before splitting the address. Negative tests omit each addend in
turn or corrupt sign extension. This assumes the parsed relocations refer
to the same symbol and addend.

## Negative ADDEND crossing into the preceding page

The fourth fixture requests a symbol at offset 8 minus 12 bytes. The
signed 24-bit field 0xfffff4 must reach byte 4092 of the preceding page.
Apple clang 21.0.0 and the Xcode assembler emitted 0xff instead of
0xa4 in both relocation descriptor high bytes. The 24-bit payload was
correct but the relocation type was 15. Passing a masked positive
0xfffff4 instead was rejected as out of range.

The checker locates both records via LC_SEGMENT_64. If the flags are
valid it links the original object directly. For the exact observed
0xff case it requires the linker to reject the untouched `borrow.o`,
reports that diagnostic and both file offsets, and links a separate
`corrected.o` with the two high bytes set to 0xa4. Any other unexpected
layout fails. The probe checks that the original stays unchanged and
rejects corrupt payload, flags and relocation-site variants.

An independent fifth fixture uses an unmodified assembly label exactly
12 bytes before its anchor. The checker compares its addresses and both
linked instruction words with the negative relocation fixture. Both
programs must return 42. The label checks the same destination without
using a negative ADDEND. A run that requires correction does not certify
assembler support for signed ADDEND syntax.

`negative-exact` establishes the signed subtraction given a symbol address
at least as large as the magnitude. `negative-pair` applies the same
adjusted address to both relocations and proves that decoding at a
page-aligned slide preserves the signed address equation. Mutations
reverse the sign, allow underflow or omit subtraction from PAGEOFF12.
