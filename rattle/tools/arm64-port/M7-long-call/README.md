# M7.5 · ADRP, ADD and indirect control transfer

Run `ANTT=/absolute/path/to/antt python3 -B check.py` on Apple Silicon with
the [bootstrap mounts](../M7-branches/README.md) and Xcode Command Line Tools.

The theorem combines [page addressing](../M7-pages/) with the projected
[branch semantics](../M7-steps/). For a common 4096-byte-aligned slide and
representable addresses, it recovers X16 from the two instruction words.
BLR X16 enters the target with LR set to the continuation 12 bytes after
ADRP. BR X16 instead preserves the incoming LR. RET X30 returns to the
continuation if LR is unchanged. The examples at +134217728 and −134217732
bytes from ADRP are just outside direct BL range at that site.

The native test explicitly requests the sequence at a short distance to
keep the fixture small. It checks the object relocations and placeholders,
then instantiates the theorem with the actual Apple-linked addresses and
words. The callee returns 41 and the instruction after BLR adds one.
Mutations change the branch PC, scratch register, page sign correction
and LR behavior.

The model tracks PC, LR and X16. It assumes executable aligned addresses,
correct symbol resolution, the arithmetic interpretation of ADRP and ADD,
and a callee that preserves the return address. It does not verify thunk
selection, allocation of scratch registers, arbitrary callee behavior or
the linker implementation.
