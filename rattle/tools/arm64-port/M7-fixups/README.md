# M7.5 — Darwin pointer rebases

Run `ANTT=/absolute/path/to/antt python3 -B check.py /path/to/trace/p`
on the signed M7-execution executable on macOS with Xcode tools installed.
No rebuild is required.

Rattle's [rebase_opcodes](../../../compiler/backend/link/src/macho/executable.rt)
emits LC_DYLD_INFO_ONLY. The reader handles the pointer type, segment
selection, ULEB address increments, immediate and ULEB run lengths, DONE
and its padding. It checks the signature, initial and maximum protections,
file ranges, ordered disjoint pointer slots and targets within file-backed
text. It requires the child and caller targets and compares every
(slot, target) pair with Apple's `xcrun dyld_info -fixups`.
The retained signed trace contained 380 constant-data rebases and two
writable-data rebases to the child and caller.

AnTT checks a general theorem and a specialization per decoded slot.
For each nonnegative eight-byte aligned slide that keeps the containing
file-backed segment within 64 bits, the theorem establishes that the slot
maps from its file position, remains aligned, starts after file-backed
text and fits all eight bytes. Adding the slide to the original pointer
modulo 2^64 gives the same address as translating its text-relative offset,
strictly below the slid text end. Targets may be unaligned, as strings are.
The negative tests cover malformed streams and changes to the slot,
target bound, run count and file position.

The proof takes segment metadata, decoded runs and little-endian pointer
values from Python as inputs. The Apple tool comparison tests this
extraction. Neither the opcode parser nor dyld's execution and memory
writes are formally verified. External symbol bindings, chained fixups,
other segment layouts and targets outside text are outside this check.
