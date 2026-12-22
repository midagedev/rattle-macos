# Writable startup data on ARM64 macOS

Stage [StartupData.antt](StartupData.antt) as `Validate.StartupData` after
[Startup](../M7-startup/Startup.antt). No generated addresses are needed.
Given a retained portable validator project with an entry certificate and
absolute mounts, run

```sh
ANTT=/path/to/antt python3 -B check.py /path/to/portable
ANTT=/path/to/antt python3 -B check.py /path/to/portable --negative
```

The negative suite imports the same proof, instantiates a 16 KiB slide and
requires eleven named false claims to fail in one kernel invocation. They
exercise protection, section flags, placement, extent and argument checks.
The tests copy the project into a temporary folder and leave its image intact.

## What is checked

`layout z fit : DataLayout z` uses the native linker layout and
`Validate.Startup.Fits z`. It checks the five segment commands in order
with the existing image and symbol certificates. The fourth segment must
be ordinary RW, with neither execute permission nor read-only flags.
The fourth section in that segment must be `__DATA,__bss`, a page-aligned
zero-fill section outside the file-backed prefix. It must fit between
the other five sections without intersecting them.

The two object addresses come from the instructions computing X3 and X4.
For every admitted slide and incoming register bank, the helper receives

| Register | Object | Required bytes |
| --- | --- | ---: |
| X3 | [Input bounds](../../../compiler/backend/runtime/src/inputs.rt) | 6 × 8 |
| X4 and X23 | [Settings and table storage](../../../compiler/backend/runtime/src/lib.rt) | 128 + 268435456 |

These extents are the runtime's requirements. An nlist entry supplies no
object size. The proof checks that each requested byte is in the declared
zero-fill range, above the checked text and below 2^64. The two aligned
ranges are disjoint. This covers both 8-byte stores in the
[wrapper](../../../compiler/backend/runtime/src/macos_arm64/start.rt),
the stack-size slot at offset 16 written by
[the C helper](../../../compiler/backend/runtime/darwin/threads.c), and
the table area starting at offset 128.

This is a static mapping certificate. It assumes successful Darwin loading
with the declared permissions and a uniform slide. The address bound
covers the accessed ranges, not every later TLS or link-edit byte at
arbitrary mathematical slides. The proof does not verify zero initialization
by the OS, the helper's behavior, global symbol ownership, dyld fixups or
the placement of the two runtime stacks.
