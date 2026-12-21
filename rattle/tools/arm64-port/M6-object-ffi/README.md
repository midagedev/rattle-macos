# ARM64 separate objects with C callers

Use a native ARM64 compiler staged with [per-crate O3](../M6-native/enable-object.py)
and Xcode command line tools.

```sh
python3 -B check.py /path/to/rattle-aarch64-macos
```

The app calls C. C calls four functions exported by a second Rattle
crate, including an indirect signed callback and a function exported
under a different name. No Rattle call reaches those functions.
The test checks the optimized shift, a negative i32 callback result,
division fallback and a ninth argument passed on the stack. The last
argument has a different weight so exchanging it with a register argument
changes the result.

Baseline, dev and per-crate O3 each run with both Apple's linker and
Rattle's signed executable writer. Both must detect an incorrect
expectation in the C caller. An additional O3 program has exports but
no C imports. Its Mach-O object must still define the four external
symbols. This checks executable linking with internal `.rto` files.
It does not produce a standalone dynamic library or verify the C ABI.

The C client and both Darwin runtime objects must be supplied. A
successful signature check alone says nothing about symbol resolution.
The archive17 executable writer accepts an omitted client as an
unresolved libSystem import. The test checks for unresolved fixture
symbols before executing any image.

For compilers staged with [enable-imports.py](../M6-native/enable-imports.py),
run `python3 -B check.py /path/to/rattle-aarch64-macos --check-imports`.
The five separate links and one direct `build -O3 --whole-program`
must produce byte-identical signed images with the check on and off.
The direct build must select ledger's optimized fee function and execute
the callback through C. Both `build` and `link` must diagnose `_price_batch`
before writing an executable when client.o is omitted. The option also requires `--executable`.

The check looks up the remaining imports in the running Mac's already
loaded libSystem and its reexports. It trusts Darwin's dynamic loader.
It cannot establish ABI compatibility, deployment on older systems,
or whether a user intended a different function with the same name.
Cross-host builds retain their existing behavior without the option.
