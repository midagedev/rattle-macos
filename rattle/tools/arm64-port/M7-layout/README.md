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
and a common nonnegative slide. The checked fetches below constrain
the initial Mach-O protection metadata. Page remapping, changes to
permissions, zero initialization, fixups and enforcement by the loader
remain outside the model.

## From file bytes to instruction fetch

`fetch-at` applies the inverse mapping at each of four consecutive bytes
and reassembles them in little-endian order at the slid PC. Given the
unstripped M7-path executable, the checker recognizes `mylib::next.thunk`
and requires the [M7-compose](../M7-compose/) symbol addresses. It copies
the 132 trace bytes and the LC_MAIN instruction into one sparse AnTT
image indexed by file offset.
AnTT checks 15 caller words, 17 callee words and the overflow breakpoint
against the constants extracted from the trace and increment models.
Every equation holds for any common slide that keeps the segment in
range. A real ARM64 fetch also requires aligned code and a compatible
slide. Other executables without that symbol exercise the first text word and
the LC_MAIN instruction as a mapping smoke test.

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

## Entry point and checked instruction access

The standalone checker requires one LC_MAIN and a zero-based file
mapping for `__TEXT`. It reads the 64-bit entryoff from the signed image
and checks that the complete instruction lies in `__TEXT,__text`. For the
unstripped trace, `main-entry` proves that translating this file position
under a common slide produces the independently resolved `_start`
address plus that slide. The command-line smoke fixture only uses the
load command, so no such independent symbol equality is claimed there.

`checked-word` accepts only the RX profile (both initial and maximum
permissions equal 5), a four-byte aligned PC and a complete four-byte
read within the file-backed segment. `checked-fetch` lifts an ordinary
word equality through those conditions. `no-tail-fetch` rules out any
word extending into zero-fill or beyond the mapping. The generated
`allowed-i` theorems apply this model to every projected instruction
and every four-byte aligned slide that keeps the segment in range.
The test changes the entry address, both permission checks, required
alignment and the last-byte boundary independently. These assertions
check file metadata and the modeled reads. They assume an unchanged
mapping and do not model the actions of dyld before control reaches
the entry point.

The shared `facts` generator defaults to the original raw fetch model
when called without options. The standalone M7-layout check requests the additional
entry and permission obligations explicitly.

Both the positive pass and the mutation pass run without the AnTT
cache. The second pass appends independently named copies of each
mutated definition and its affected theorem. The checker requires a
diagnostic naming every expected failing theorem.

### Checked reads for M7-execution

Run `ANTT=/absolute/path/to/antt python3 -B check_rx.py /path/to/trace/p`
on the signed fixture. To generate the Loaded module, call
`checked_layout.execution_layout(exe.read_bytes(), expected)` with a
mapping from unslid PCs to instruction words. This preserves the raw
fetch indices for 17 child instructions, 15 caller instructions and
one overflow instruction. The separate entry check above covers LC_MAIN.

For a slide divisible by four that keeps the text segment within 64 bits,
`rx-fetch` proves that each member of `trace-pc` yields
`some (read-image z (p + z))` through the segment's checked RX reader.
For example, `rx-0 z fits aligned ∙ ap some (fetch-0 z fits)` gives the
actual word at the first PC. The test imports all 33 pairs and checks
these equalities. It rejects altered address sets, invalid alignment,
an address between functions and a wrong fetch index. The PC set is
fixture-specific. The proof assumes the Python extraction of bytes and
load commands and does not establish control-flow reachability.
