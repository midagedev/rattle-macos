#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
compiler=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
cd "$(dirname "$0")/../../.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
build() {
  "$compiler" build --unproved --threads 2 "$@" --crate-name app --output "$tmp/app.o" \
    --library-crates core core="$PWD/library/core/src/lib.rt" \
    app="$PWD/tools/arm64-port/M5-quick/constant.rt,core" </dev/null
}
# A missing input distinguishes early target validation from a later codegen
# failure. Exercise both spellings of the target order and both retry policies.
expect_failure() {
  local message=$1
  shift
  if "$compiler" "$@" --crate-name app --output "$tmp/app.o" "$tmp/missing" \
      </dev/null >"$tmp/out" 2>"$tmp/error"; then
    echo "unexpected success: $*" >&2
    exit 1
  fi
  test ! -e "$tmp/app.o"
  grep -Fq -- "$message" "$tmp/error" || { cat "$tmp/error" >&2; exit 1; }
}
for step in build object verdict; do
  args=("$step")
  if [ "$step" = build ]; then args+=(--unproved); fi
  for order in 1 2; do
    flags=(-O3 --target aarch64-macos)
    if [ "$order" = 2 ]; then flags=(--target aarch64-macos -O3); fi
    for mode in default whole; do
      options=("${args[@]}" "${flags[@]}")
      if [ "$mode" = whole ]; then options+=(--whole-program); fi
      for retry in allow refuse; do
        if [ "$retry" = refuse ]; then options+=(--no-fallback); fi
        expect_failure 'native -O3 is unavailable for aarch64-macos' "${options[@]}"
      done
    done
  done
done
for option in --incremental --watch; do
  expect_failure 'takes neither' build --unproved --target aarch64-macos -O3 "$option"
done
# These routes should reach input validation, not the native O3 guard.
expect_failure "$tmp/missing" verdict --mir --logic-hashes "$tmp/missing" --target aarch64-macos -O3
expect_failure "$tmp/missing" object --target aarch64-macos --baseline
echo "Checked 24 O3 refusals, incremental/watch and two unaffected input paths"
# Also use real sources, so a parse error on a dummy input cannot hide a regression.
if build --target aarch64-macos -O3 --whole-program --no-fallback 2>"$tmp/error"; then
  exit 1
fi
test ! -e "$tmp/app.o"
grep -F 'native -O3 is unavailable for aarch64-macos' "$tmp/error"
build --target aarch64-macos --baseline
file "$tmp/app.o" | grep 'Mach-O.*arm64'
