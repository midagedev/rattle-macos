# M7.6 · A linked Rattle → C → Rattle register transfer

On Apple Silicon with Xcode command line tools, use a native compiler built
with the M6 hosted import path.

```sh
ANTT=/path/to/antt python3 -B check.py --compiler /path/to/rattle-aarch64-macos
```

This runs [the transitive FFI test](../M6-object-ffi/transitive.py) with
`--library-crates helper`. Two modules declare the same C function. The test
calls each in turn in separate executables and checks that each returns 42.
For retained outputs, use `--retained DIR` containing `first` and `second` to
check only their machine code and proofs.

## What is checked

The [Apple adapter emitter](../../../compiler/backend/abi/ffi/adapters/src/code.rt)
saves the incoming argument registers before setting up the foreign call.
The checker reads all 47 adapter instructions in each linked executable plus
the two instructions of the C leaf. It requires the exact register choices
and control flow of this scalar fixture. The STR offsets are decoded from
the actual words. Different valid code shapes need separate review.

* [Layout](src/Lib.antt) proves the stack-limit comparison succeeds, the
  foreign SP is 16-byte aligned and 192 bytes below entry, the argument and
  X19 reload addresses match the frame coordinates, and SP is restored.
* The generated AnTT target proof uses the linked BL word and the address
  of `_invoke`. The accepted leaf is UBFM (LSL #1) followed by RET.
* The generated transfer proof applies the twenty saves and the result
  store in order to one arbitrary [byte memory](../M7-memory/src/Lib.antt).
  For arbitrary 64-bit incoming registers, the C argument equals entry X0,
  the Rattle result X6 equals twice that input modulo 2^64, and the reloads
  recover entry X19, X29 and X30, including the caller's return address.
* Eleven instruction corruptions per executable must fail decoding.
  AnTT must also reject a legal D7 spill redirected over saved X0, an
  unchanged-result claim and a claim that RET reloads the old frame pointer.

## Boundary

This is a local proof under a checked instruction template. Python, nm and
otool supply the word-to-operation mapping and symbol addresses. AnTT checks
the resulting arithmetic and memory claims separately. It assumes ordinary
A64 instruction semantics, including BL/RET, the declared register mapping,
an aligned low-half entry SP with 192 writable private bytes below it,
X27 at or below the final SP, and stable executable code. The saves start
before the stack-limit check. This result excludes overflow, asynchronous
interference, general C callees, other signatures, callbacks, the caller's
path to the adapter and the loader. It does not establish whole-program ABI
correctness.
