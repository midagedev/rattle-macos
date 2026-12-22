#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Tests library/redundant on arm64 macOS: flipped bits, runs that must not be merged, and what doesn't compile.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
build=$here/../../tools/rattle-mac/build.sh
[ $# = 1 ] || { echo "usage: $0 WORK" >&2; exit 2; }
mkdir -p "$1"
work=$(mktemp -d "$1/redundant.XXXXXXXX")
fail() { echo "FAIL: $*" >&2; exit 1; }

for mode in quick unproved-o3; do
  for program in flips merging; do
    out=$work/$program-$mode
    "$build" "$here/redundant-$program.crates" -o "$out" --$mode --jobs 1 > "$out.log" 2>&1 || { cat "$out.log" >&2; fail "$out"; }
    status=0
    "$out" || status=$?
    [ $status = 42 ] || fail "$program with --$mode gave $status"
  done
  # Two calls of `two` and one of `three`.
  calls=$(otool -tvV "$work/merging-$mode" | grep -cE 'bl[[:space:]].*redundant::run') || true
  [ "$calls" = 7 ] || fail "--$mode left $calls of 7 runs"
done

refuses() { # MESSAGE CODE
  printf 'use redundant::two;\nfn main() -> u8 { %s }\n' "$2" > "$work/refused.rt"
  printf 'redundant %s core\nrefused refused.rt std redundant\n' "$here/../../library/redundant/src/lib.rt" > "$work/refused.crates"
  if "$build" "$work/refused.crates" -o "$work/refused" --quick --jobs 1 > "$work/refused.log" 2>&1; then fail "compiled: $2"; fi
  grep -qF -- "$1" "$work/refused.log" || { cat "$work/refused.log" >&2; fail "another error for: $2"; }
}
refuses "a borrowed value doesn't live long enough" 'let words = [1u8, 2]; two(|| words[0]).is_ok() as u8'
refuses "doesn't implement \`Copy\`" 'let words = vec![1u8, 2]; two(move || words[0]).is_ok() as u8'
refuses "doesn't implement \`Eq\`" 'let x = 1.0f64; two(move || x).is_ok() as u8'
echo 'PASS: redundant'
