#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Compares variant B's LLVM lowering of extern "C" with the baseline, and checks that it refuses a struct by value.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
tools=$here/../../tools
[ $# = 1 ] || { echo "usage: $0 WORK" >&2; exit 2; }
mkdir -p "$1"
work=$(mktemp -d "$1/llvm-c.XXXXXXXX")
work=$(cd "$work" && pwd -P)
RATTLE_BIN=$(command -v "${RATTLE_BIN:-rattle}")
export RATTLE_BIN

# Builds NAME.crates with the baseline, then lowers the same crates' MIR with LLVM: NAME and NAME-llvm.
build() {
  local name=$1 crate root deps dep dir options mirs=()
  "$tools/rattle-mac/build.sh" "$here/llvm-c/$name.crates" -o "$work/$name" --store "$work/store" > "$work/$name.log" 2>&1 ||
    { cat "$work/$name.log" >&2; exit 1; }
  dir=$work/$name.build
  while IFS=$'\t' read -r crate root deps; do
    options=()
    for dep in $deps; do
      options+=(--interface "$(output "$dir" "$dep" interface)")
      options+=(--codegen-interface "$(output "$dir" "$dep" codegen-interface)")
    done
    "$RATTLE_BIN" mir --library-crates core,os,access,heap,global,alloc,std --crate-name "$crate" \
      --target aarch64-macos ${options[@]+"${options[@]}"} --output "$dir/$crate.mir" "$root" >> "$work/$name.log" 2>&1
    mirs+=("$dir/$crate.mir")
  done < <(python3 -c 'import json, sys
for r in json.load(open(sys.argv[1]))["rattle"]: print(r["name"], r["root"], " ".join(r["deps"]), sep="\t")' "$dir/plan.json")
  clang -arch arm64 -O2 -c "$here/llvm-c/$(sed -n 's/^.* c://p' "$here/llvm-c/$name.crates")" -o "$dir/native.o"
  MIR2LL_FLAGS=--strict LINK_OBJECTS="$dir/native.o" \
    "$tools/variant-b-llvm/build.sh" "$work/$name-llvm" macos-arm64 O3 "${mirs[@]}" > "$work/$name-llvm.log" 2>&1
}
output() { python3 "$tools/rattle-mac/crates.py" keys "$1/last-build.json" "$work/store" "$2" "$3"; }

cat > "$work/expected" <<'END'
narrow -969999
many -975
mix 4
call_back -2
exported -3
imported -7
static -4 -5
libSystem true
variadic 234 256
boxed -874
END
build app || { tail -20 "$work/app.log" "$work/app-llvm.log" >&2; echo 'FAIL: LLVM build' >&2; exit 1; }
for program in app app-llvm; do
  "$work/$program" > "$work/$program.txt" || { echo "FAIL: $program exits with $?" >&2; exit 1; }
  diff "$work/expected" "$work/$program.txt" || { echo "FAIL: $program" >&2; exit 1; }
done
if build struct; then echo 'FAIL: a struct by value was accepted' >&2; exit 1; fi
grep -qF 'a struct or slice by value' "$work/struct-llvm.log" || { cat "$work/struct-llvm.log" >&2; exit 1; }
echo 'PASS: extern "C" through LLVM'
