# Two literal u8 arguments through a direct entry call

Run from this directory on Apple Silicon with the native compiler and AnTT
configured. The generator copies the same pair library and proof support as
the validator fixtures.

```sh
tmp=$(mktemp -d)
python3 -B call_pair_fixture.py "$tmp"
export RATTLE_PROVE_ARGS="--threads 2"
for name in diff sum; do
    out="$tmp/call-pair-$name"
    bash ../../rattle-mac/build.sh "$out/crates" --prove -o "$out/p" || exit 1
done
python3 -B call_pair.py "$tmp/call-pair-diff/p" --native
python3 -B call_pair.py "$tmp/call-pair-sum/p" --native --sum
```

The expected process statuses are 167 for `diff8(231, 64)` and 229 for
`sum8(171, 58)`. For a source baseline build use `--self-link` in place of
`--prove` and pass `--direct` to call_pair.py.

## What the checks establish

- `A64Dispatch.CallPair` follows the entry function through the call request
  with both arguments in order, the existing binary leaf and the entry
  continuation. It separately covers language faults. The machine return
  proof requires strict arithmetic to be defined.
- `ValidateLeaf.CallerPair` checks a 16-word caller and delegates the 21-word
  child to `ValidateLeaf.Pair`. MOVZ writes X0 and X1 at offsets 28 and 32.
  BL at offset 36 must reach the selected leaf and save PC + 40. The proof
  follows both returns, the two stack guards, X6, X17 and the frame registers.
  The stacked frames need 96 and 112 bytes respectively.
- `validateMemory` refines final word-cell memory to little-endian bytes,
  proves the values at all eight reloads and preserves every byte outside
  [SP − 152, SP). It assumes aligned SP, valid input bytes, representable
  saved registers and physically writable stack storage. Logical stack limit
  failure is distinct from a hardware memory fault.
- The enclosing validator stages `FetchPair.antt` after `FetchSlide.antt`.
  It checks instruction fetches, both trap targets and the saved link under
  the same aligned, nonwrapping image slide. Fault paths stop at BRK.

The standalone checker trusts nm and otool for extraction. It checks 55
declarations, including synthetic forward and backward calls, and requires
41 rejected mutations. The enclosing validator binds the actual MIR entry,
callee ID, symbols and signed executable bytes.

The optional native probe copies both function bodies verbatim at the same
relative addresses. It replaces only the external BRK with a branch to a
register recorder. With a physically valid stack it tests X27 allowances
of 0, 95, 96, 207, 208, 209 and 4096 bytes. It checks the exact remaining
frame depth, link, guard result and both argument registers. This observes
guard control flow without depending on debugger or OS handling of BRK.
