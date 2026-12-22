#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# library.sh [--dynamic] [--prove] NAME PATH/TO/src/lib.rt NEW_OUTPUT_DIRECTORY
set -euo pipefail
dynamic= prove=
while [[ ${1:-} = --dynamic || ${1:-} = --prove ]]; do
  if [[ $1 = --prove ]]; then prove=prove; else dynamic=1; fi
  shift
done
if [[ $# != 3 ]]; then
  echo "usage: $0 [--dynamic] [--prove] NAME PATH/TO/src/lib.rt NEW_OUTPUT_DIRECTORY" >&2
  echo "       $0 [--dynamic] [--prove] --crates PATH/TO/library.crates NEW_OUTPUT_DIRECTORY" >&2
  exit 2
fi
here=$(cd "$(dirname "$0")" && pwd)
# The tree with library/ and the runtime. An installed compiler has its own.
RATTLE_SRC=${RATTLE_SRC:-$(cd "$here/../.." && pwd)}
export RATTLE_SRC
if [[ -e $3 || -L $3 ]]; then
  echo "library.sh: output already exists: $3" >&2
  exit 2
fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
rustc=${RUSTC:-rustc}
"$rustc" --edition 2021 --crate-type rlib --crate-name rattle_build \
  "$here/../cargo/rattle-build/src/lib.rs" -o "$tmp/librattle_build.rlib"
"$rustc" --edition 2021 "$here/library/driver.rs" \
  --extern "rattle_build=$tmp/librattle_build.rlib" -o "$tmp/driver"
"$tmp/driver" "$1" "$2" "$tmp" $prove >"$tmp/build.log"
# An archive can contain duplicate strong symbols. If the linker takes
# the user's export instead of startup, the runtime is never initialized.
nm -gUj "$tmp/librattle_build_objects.a" >"$tmp/exports"
if grep -Ex '_rattle_(library_init|build_park)' "$tmp/exports" >&2; then
  echo "library.sh: reserved runtime symbol exported by the crate" >&2
  exit 1
fi
clang -arch arm64 -Wall -Werror -O2 -c "$here/library/start.c" -o "$tmp/start.o"
ar rcs "$tmp/librattle_build_objects.a" "$tmp/start.o"
if [[ $dynamic ]]; then
  name=$1
  # The last crate of a manifest names the library.
  if [[ $1 = --crates ]]; then name=$(awk '{ sub(/#.*/, "") } NF { n = $1 } END { print n }' "$2"); fi
  { nm -gUj "$tmp/librattle_build_objects.a" | awk '/:$/ { own = $0 ~ /rattle\.o\)?:$/; next } own && NF' |
      grep -v '^_rattle_build_'; echo _rattle_library_init; } >"$tmp/public"
  clang -arch arm64 -Wall -Werror -O2 -c "$here/library/pin.c" -o "$tmp/pin.o"
  # The code finds its own start by the header, whose symbol has another name in a dylib.
  clang -arch arm64 -dynamiclib -Wl,-all_load "$tmp/librattle_build_objects.a" "$tmp/pin.o" \
    -Wl,-alias,__mh_dylib_header,__mh_execute_header -Wl,-exported_symbols_list,"$tmp/public" \
    -install_name "@rpath/lib$name.dylib" -o "$tmp/lib$name.dylib"
fi
mkdir -- "$3"
out=$(cd -- "$3" && pwd)
cp "$tmp/build.log" "$tmp/rattle_bindings.rs" "$here/library/rattle.h" "$out/"
cp "$tmp/librattle_build_objects.a" "$out/"
if [[ $dynamic ]]; then cp "$tmp/lib$name.dylib" "$out/"; fi
