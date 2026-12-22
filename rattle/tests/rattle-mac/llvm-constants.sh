#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Compares variant B's LLVM lowering of constants with the baseline: constants whose fields are all `u8`,
# or that have none, and three of the language's tests that such constants once made wrong.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
tests=$(cd "$here/.." && pwd)
tools=$tests/../tools
[ $# = 1 ] || { echo "usage: $0 WORK" >&2; exit 2; }
mkdir -p "$1"
work=$(mktemp -d "$1/llvm-constants.XXXXXXXX")
work=$(cd "$work" && pwd -P)
RATTLE_BIN=$(command -v "${RATTLE_BIN:-rattle}")
export RATTLE_BIN

fail() { echo "FAIL: $*" >&2; exit 1; }
output() { python3 "$tools/rattle-mac/crates.py" keys "$1/last-build.json" "$work/store" "$2" "$3"; }

# compare NAME ROOT STATUS [EXPECTED]: the program with the baseline and with LLVM. The library's MIR is made once.
compare() {
  local name=$1 root=$2 wanted=$3 expected=${4:-/dev/null} dir=$work/$1.build crate path deps dep mir mode status options mirs=()
  printf '%s %s std\n' "$name" "$root" > "$work/$name.crates"
  "$tools/rattle-mac/build.sh" "$work/$name.crates" -o "$work/$name" --store "$work/store" > "$work/$name.log" 2>&1 ||
    { tail -20 "$work/$name.log" >&2; fail "$name: baseline build"; }
  while IFS=$'\t' read -r crate path deps; do
    mir=$work/$crate.mir
    if [ ! -f "$mir" ]; then
      options=()
      for dep in $deps; do
        options+=(--interface "$(output "$dir" "$dep" interface)")
        options+=(--codegen-interface "$(output "$dir" "$dep" codegen-interface)")
      done
      "$RATTLE_BIN" mir --library-crates core,os,access,heap,global,alloc,std --crate-name "$crate" \
        --target aarch64-macos ${options[@]+"${options[@]}"} --output "$mir" "$path" >> "$work/$name.log" 2>&1 ||
        { tail -20 "$work/$name.log" >&2; fail "$name: MIR of $crate"; }
    fi
    mirs+=("$mir")
  done < <(python3 -c 'import json, sys
for r in json.load(open(sys.argv[1]))["rattle"]: print(r["name"], r["root"], " ".join(r["deps"]), sep="\t")' "$dir/plan.json")
  MIR2LL_FLAGS=--strict "$tools/variant-b-llvm/build.sh" "$work/$name-llvm" macos-arm64 O3 "${mirs[@]}" \
    > "$work/$name-llvm.log" 2>&1 || { tail -20 "$work/$name-llvm.log" >&2; fail "$name: LLVM build"; }
  for mode in "$name" "$name-llvm"; do
    status=0
    "$work/$mode" > "$work/$mode.txt" || status=$?
    [ "$status" = "$wanted" ] || fail "$mode exits with $status, wanted $wanted"
    diff "$expected" "$work/$mode.txt" || fail "$mode"
  done
  echo "PASS: $name"
}

compare byte_constants "$here/llvm-constants/main.rs" 0 "$here/llvm-constants/expected"
compare discriminants_proved "$tests/language/tags/discriminants/proved/src/main.rt" 0
compare projected_members "$tests/dialect/projected_members/src/main.rt" 0
compare constants "$tests/language/constants/src/main.rt" 42
