# M7.5 · Mach-O section layout under a common slide

Run `ANTT=/absolute/path/to/antt python3 -B check.py` on Apple Silicon with
Xcode Command Line Tools. By default Clang builds a small executable with
initialized and zero-filled data. Pass the signed executable from
[M7-path](../M7-path/) as the sole argument to inspect its actual layout.
The checker invokes `codesign -v` and reads the file without executing it.

For a thin little-endian ARM64 executable the checker turns LC_SEGMENT_64
records into AnTT declarations. It checks file and virtual bounds, section
containment, and separation of adjacent nonempty intervals in sorted order
for both segments and sections. Empty ranges still get containment checks.
Zero-fill sections, including TLS zero-fill, occupy only a virtual range.

For each file-backed section, `map-section` proves that every byte lies
in the segment's file range. Translating that byte relative to the segment
base gives its section address plus the same byte index and slide. The
inverse recovers the original file position. The slid segment must fit
the 64-bit address space. Three mutations change the translation by a
byte, permit a one-byte overrun or allow adjacent ranges to overlap.

The Python parser, sorting and coverage of the generated declarations
are trusted. The proof assumes conventional low-address segment mapping
and a common nonnegative slide. It does not model loader permissions,
page remapping, zero initialization, fixups or signature enforcement.

## From file bytes to instruction fetch

`fetch-at` applies the inverse mapping at each of four consecutive bytes
and reassembles them in little-endian order at the slid PC. Given the
unstripped M7-path executable, the checker recognizes `mylib::next.thunk`
and requires the [M7-compose](../M7-compose/) symbol addresses. It copies
132 actual bytes into one sparse AnTT image indexed by file offset.
AnTT checks 15 caller words, 17 callee words and the overflow breakpoint
against the constants extracted from the trace and increment models.
Every equation holds for any common slide that keeps the segment in
range. A real ARM64 fetch also requires aligned code and a compatible
slide. Other executables without that symbol exercise a single word at
the start of the text section as a mapping smoke test.

Two extra negative tests flip a bit in the first modeled file byte and
omit the slide from the inverse mapping. The executable stays unchanged.
The model assumes these file bytes are present unchanged after loading.
Symbol lookup, extraction of the expected encodings and the sparse image
construction are trusted. Bytes outside this projection are unspecified
for proof purposes and default to zero in the generated model.

## Fetched call execution

For the unstripped trace, `fetched-call` connects the fetch at the
caller's slid PC to [A64Steps.execute](../M7-steps/src/Lib.antt). The
proof reads the BL from the modeled file bytes and decodes its signed
displacement. The resulting PC is the slid `mylib::next.thunk` address,
X30 equals the call PC plus four, and the projected payload is unchanged.
The checker substitutes layout values in `Call.antt.in` before checking
the theorem. Two mutations change the continuation and the destination.
Both must fail in `fetched-call`. This single-step result assumes entry
at the call site and the projected ARM64 instruction semantics. Execution
of the callee is outside this theorem.

## Returning through the same image

`fetched-return` carries the state established by `fetched-call` into an
explicit obligation for the callee. Assume it reaches its RET at
`mylib::next.thunk + 64` with X30 restored to the value set by BL. The
payload at that point can be arbitrary. The proof fetches RET X30 from
the same slid image and executes it using `A64Steps.resume`. The resulting
PC equals the slid continuation in `app::main.thunk`, X30 and the callee's
final payload are preserved, and fetching at that PC produces the expected
caller instruction. Mutations corrupt the restored LR or shift the RET or
continuation fetch by one word. The intervening callee instructions and
the execution of the continuation remain separate obligations.
