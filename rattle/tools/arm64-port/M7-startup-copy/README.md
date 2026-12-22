# Darwin input contents after the two copy loops

[StartupCopy.antt](StartupCopy.antt) executes the [checked
requests](../M7-startup-policy) over the existing
[DarwinMemory](../M7-memory) byte model. Run against a retained portable
entry with the original report, Startup and absolute mounts.

```sh
ANTT=/path/to/antt nice -n 10 python3 -B check.py /path/to/portable --negative
```

The driver stages missing helper modules in a temporary directory. For
integration, first select the supported helper, prefix and policy layouts
and stage those modules. Then call `input_copy.stage(src, lib)` and use
its returned library text. No additional compiler build or mount is
needed.

## Result

`verified` applies to arbitrary input lists, valid byte RAM, aligned
image slides allowed by Startup.Fits and representable input regions
separate from the 48-byte bounds table. X3 from the linked entry
supplies the table address. It combines `StartupPolicy.copies` with
`facts` to obtain `Checked`. Its component 3 is a `Layout` with these
properties.

* `argv` and `envp` recover bounds[0] and bounds[1], every pointer via
  an eight-byte little-endian load, each string byte including its
  terminating zero and each list's final null pointer. The copied
  strings have no earlier zero.
* `rest` recovers bounds[2..5] in order as the end of all strings,
  region base, first environment pointer slot and first data byte.
* `preserve` and `bytes` show that every modeled byte outside the
  written input interval and bounds table is unchanged and all final
  bytes remain in range. The extra byte at the end of the requested
  allocation is explicitly preserved in component 4 of `Checked`.

Each `phase` writes its bounds word, performs the ordered memcpy and
pointer-store pairs and writes a null pointer. `finish` writes the two
remaining word pairs in low-address order. The proof reads each source
from the memory **at that call**. Earlier writes preserve the source
because `Sources` requires every source byte through its terminator to
be outside both output ranges. Input strings can alias one another.
`Incoming` binds the pointer lists to the C arguments. Given protected
input vectors, `vectors` proves they still read back after execution,
including the environment terminator when envp is non-null.

## Boundary

This is a sequential refinement of the two accepted loop traces through
the last bounds store. Assume successful, accessible, sufficiently
aligned and fresh output mappings, valid input pointers and strings,
strlen returning the specified lengths and the observed instruction and
ABI behavior from StartupPolicy. The abstract libc transfer copies
exactly the specified bytes and leaves every other modeled byte
unchanged. External stack scratch and call-private writes are excluded
from this RAM view. There is no simultaneous writer. STP is modeled
as two word stores without an atomicity claim. The theorem does not
verify libc itself, the loader or subsequent writes by other code.

[Cases.antt](Cases.antt) instantiates both vectors with a shared source
string and places a nonzero sentinel in the spare byte. The seven
negative controls change the pointer stride, terminator, sentinel, two
bounds values and the two separation conditions.
