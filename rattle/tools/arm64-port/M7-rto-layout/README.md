# From retained object order to loaded text

```sh
ANTT=/path/to/antt nice -n 10 python3 -B check.py /path/to/entry --mutations
```

Use a retained signed baseline direct-call case accepted by M7-rto-call.
The standalone checker reads the same manifest and uses the same complete
ObjectChecks proof. No compiler rebuild or new executable is needed.
The helper `render(proof, top, child)` returns one ObjectLayout module
for staging after ObjectChecks and Startup. Its interface is

```text
layout-ok : Layout
load : (z : ℕ) → Fits z → Loaded z
```

`Loaded z` pairs Layout and the existing Resolved z result with both
executable spans and shifted fetches at **computed** addresses.

## Placement model

* `cli/src/stored.rt` loads the reached items. The ordering key in
  `backend/link/prune/src/choice.rt` is file number, block start and block
  end. Here the two needed groups are in different files, so the first
  component decides their order. AnTT checks both qualified MIR names
  against the crate names at the proposed manifest positions and requires
  the leaf to precede the caller.
* `backend/link/src/layout/measure.rt` measures batches in order.
  `object/src/contents.rt` under that backend gives Code alignment 1.
  `link/src/section.rt` reserves its size plus slack. The theorem
  `rounded` proves this specialization rounds up to the nearest 16-byte
  multiple for every size, including zero. The verified four-definition
  groups each contain a 16-byte Recipe, an empty Thunk, a Function with
  four final zero bytes, and Descriptors in a different section.
* The modeled first text address is the Mach-O base plus the header and
  load commands rounded up to a 16 KiB page. The signed file has to agree
  on both the file offset and virtual address. The computed functions
  must match both symbol addresses, every patched instruction, and all
  zero bytes through the ends of their slots. The two groups together
  must end exactly at the independently decoded LC_MAIN startup address.
* `forced` proves that **any** placement of these two non-overlapping
  groups in this order before LC_MAIN gives the same function PCs.
  The empty gaps follow from their combined sizes and the measured
  interval. No enumeration of dead functions is required.

The command checks selected linker source fragments for changes. These
checks are maintenance aids. The proof checks the resulting layout of
this profile, leaving the compiler implementation, historical input
selection and pruning algorithm outside the theorem. File acquisition,
the normalized manifest order, and pairing each object with its crate
are trusted. It does not require that unrelated batches disappear
entirely, only that no additional occupied text slots fit in this prefix.
The contents of the recipes and the data relocation targets are separate
from the executable instruction and padding checks.

After entrypoint staging, `supports(image, proof, top, child)` returns
true for the exact text budget, false for a longer aligned prefix, and
raises ValueError for malformed inputs or insufficient room. A caller
can retain its existing relocation certificate for the longer profile.
It must never downgrade a failed proof. The predicate is a prefilter
for M7-validate, which separately validates the image and startup.
