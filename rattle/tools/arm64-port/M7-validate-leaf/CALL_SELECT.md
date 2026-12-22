# Calling a branched u8 min/max leaf

Run on Apple Silicon with the native compiler and AnTT configured.

```sh
tmp=$(mktemp -d)
python3 -B call_select.py "$tmp" --generate
export RATTLE_PROVE_ARGS="--threads 2"
for name in left right tie; do
    bash ../../rattle-mac/build.sh "$tmp/$name.crates" --prove -o "$tmp/$name/p" || exit 1
done
python3 -B call_select.py "$tmp" --native
```

Use `--case left`, `--case right` or `--case tie` for one existing executable.
The three programs exercise the same two-literal entry shape with different
branch decisions.

| Case | Callee | Exit | X17 |
| --- | --- | ---: | ---: |
| left | smaller8(37, 190) | 37 | 1 |
| right | larger8(37, 190) | 190 | 0 |
| tie | smaller8(171, 171) | 171 | 0 |

`A64Dispatch.CallSelect.compose` uses the existing entry and continuation
proofs with `A64Dispatch.Select.agree` for the branch. `CallerSelect` reuses
`CallerPair` for both MOVZ instructions, BL, the incoming frame and the
return sequence. It invokes the generic unsigned selection proof for the
entire child. The entry frame reserves 96 bytes and the child reserves 128.
A successful call restores SP, FP and LR, returns the selected input in X6
and leaves the predicate in X17. The little-endian refinement checks both
argument cells before and after the Boolean spill, the condition at SP − 160,
the value at SP − 152, the caller's copy at SP − 40 and both saved frame pairs.
It preserves each byte outside [SP − 160, SP).

The enclosing validator stages `FetchSelect.antt` after `FetchSlide.antt`
and `FetchPair.antt`. It checks RX fetches at a common aligned, nonwrapping
slide, including BRK, and the byte snapshots at either stack guard failure.
The model assumes a physically writable, aligned stack with valid bytes,
stable code and representable addresses. A short logical stack can still
save the frame pair before the guard is checked.

The standalone harness uses nm and otool for extraction. Across all three
programs it checks 48 declarations and rejects 45 mutations. The enclosing
validator binds both word lists to the signed image and verdict MIR. The
optional native observer preserves both bodies and branch distances, replacing
only the external BRK with a branch to a register recorder. It checks stack
allowances of 0, 95, 96, 223, 224, 225 and 4096 bytes. The equal case checks
X17 and the spilled Boolean so a right-arm tie cannot pass unnoticed as a
left-arm tie simply because the two return values are equal.
