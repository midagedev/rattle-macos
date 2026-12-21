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
