#!/opt/homebrew/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# 4B.1: the real runtime crate (compiler/backend/runtime/src, every module) through stage0's reference
# front end and backend-a64, on the real object/assembler/base/limits/std crates, with a test program
# that runs natively here.
#
#   run.sh a64       runtime on the A64 assembler; a64/main.rt checks that every starter gives the macOS
#                    runtime and that it is A64 only. Wants exit 42.
#   run.sh x86       runtime and runtime_head (git HEAD's src) on the x86 assembler; x86/main.rt checks
#                    that object/Linux/Libc are byte-identical to HEAD's (exit 42), then `program macos`
#                    must find x86 relocations (42). Compares the symbol keys with a64's output, if there.
#   run.sh negative  a64, with a type error put into the copy of launch.rt (a Linux-only module): stage0
#                    must refuse it, so the Linux modules are checked in an A64 build too.
#   run.sh keys      only the comparison of the two key sets.
#
# OUT (default scratch/w4b-4B.1) gets MODE/{tree,work,program,stage0.out,stage0.err,run.out}. BASE
# defaults to P3.6's WORK of the same assembler (read only; stage0-cache.sh clones it), or for negative
# to OUT/a64/work. It takes one of the two build slots for the stage0 run only, with JOBS=2.
set -uo pipefail
[ $# = 1 ] || { echo "usage: run.sh a64|x86|negative|keys" >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../.." && pwd)
mode=$1
top=${OUT:-/Volumes/StorSSD/rattle/scratch/w4b-4B.1}
out=$top/$mode
p36=/Volumes/StorSSD/rattle/scratch/w3-P3.6/s0

keys() {
  local a=$top/a64/run.out x=$top/x86/run.out
  [ -f "$a" ] && [ -f "$x" ] || { echo "keys: need both $a and $x"; return 1; }
  if cmp -s <(grep '^keys ' "$a" | tr ' ' '\n' | tail -n +2 | sort) \
            <(grep '^keys ' "$x" | tr ' ' '\n' | tail -n +2 | sort); then
    echo "keys: the macOS runtime defines the same $(grep '^keys ' "$a" | wc -w | awk '{print $1 - 1}') symbols as the x86 Linux runtime"
  else
    echo "keys: FAIL, the symbol sets differ:"
    diff <(grep '^keys ' "$a" | tr ' ' '\n' | tail -n +2 | sort) \
         <(grep '^keys ' "$x" | tr ' ' '\n' | tail -n +2 | sort) | head -20
    return 1
  fi
}
[ "$mode" = keys ] && { keys; exit; }

case $mode in
  a64 | negative) asm=a64 ;;
  x86) asm=x86 ;;
  *) echo "run.sh: no mode $mode" >&2; exit 2 ;;
esac
if [ "$mode" = negative ] && [ -z "${BASE:-}" ] && [ -f "$top/a64/work/sums" ]; then
  base=$top/a64/work
else
  base=${BASE:-$p36/$asm.work}
fi

rm -rf "$out/tree" "$out/work" "$out/program" "$out/program.sums.new"
mkdir -p "$out/tree"
tree=$out/tree
cp -R "$repo/compiler/backend/runtime/src" "$tree/runtime"
if [ "$mode" = negative ]; then
  # An i64 where Imm takes an i32, in a module that only the x86 Linux runtime uses.
  perl -pi -e 's/asm\.emit\(Alu\(Add, Rbx, Imm\(4096\)\)\);/asm.emit(Alu(Add, Rbx, Imm(4096i64)));/' \
    "$tree/runtime/launch.rt"
  grep -q 'Imm(4096i64)' "$tree/runtime/launch.rt" || exit 3
fi
if [ "$asm" = x86 ]; then
  mkdir -p "$tree/runtime_head/macos_arm64"
  (cd "$repo" && git ls-tree --name-only HEAD compiler/backend/runtime/src/ compiler/backend/runtime/src/macos_arm64/) |
    while read -r path; do
      case $path in *.rt) git -C "$repo" show "HEAD:rattle/$path" > "$tree/runtime_head/${path#compiler/backend/runtime/src/}" ;; esac
    done
  cp "$here/x86/main.rt" "$tree/main.rt"
else
  cp "$here/a64/main.rt" "$tree/main.rt"
fi
mkdir -p "$tree/app" && mv "$tree/main.rt" "$tree/app/main.rt"

# The crates up to the assembler are P3.6's lines, so that its WORK's steps for them are kept.
r=$repo
{
  cat <<EOF
core $r/library/core/src/lib.rt
os $r/library/os/src/lib.rt core
access $r/library/access/src/lib.rt core os
global $r/library/global/src/lib.rt core
alloc $r/library/alloc/src/lib.rt core global
heap $r/library/heap/src/lib.rt core access os
std $r/library/std/src/lib.rt core access alloc global heap os
std_lemmas $r/compiler/lemmas/std/src/lib.rt core std
goal_lemmas $r/compiler/lemmas/goals/src/lib.rt core std_lemmas std
limits $r/compiler/limits/src/lib.rt core goal_lemmas std
base $r/compiler/base/src/lib.rt core goal_lemmas std_lemmas limits std
stack $r/compiler/base/stack/src/lib.rt core goal_lemmas limits std
encoding $r/compiler/encoding/src/lib.rt core base goal_lemmas std_lemmas limits std
mir $r/compiler/mir/src/lib.rt core base stack encoding goal_lemmas std_lemmas limits std
layout $r/compiler/backend/abi/layout/src/lib.rt core base stack goal_lemmas std_lemmas limits mir std
pool $r/compiler/pool/src/lib.rt core goal_lemmas limits std
object $r/compiler/backend/object/src/lib.rt core base encoding goal_lemmas std_lemmas limits pool std
EOF
  if [ "$asm" = a64 ]; then
    echo "arm64_encode $r/compiler/backend/arm64/encode/src/lib.rt core std"
    echo "assembler $r/compiler/backend/arm64/assembler/src/lib.rt core arm64_encode object limits std"
  else
    echo "assembler $r/compiler/backend/x86/assembler/src/lib.rt core object base goal_lemmas limits std"
  fi
  echo "runtime $tree/runtime/lib.rt core object assembler base goal_lemmas limits std"
  if [ "$asm" = x86 ]; then
    echo "runtime_head $tree/runtime_head/lib.rt core object assembler base goal_lemmas limits std"
    echo "app $tree/app/main.rt core std base encoding object runtime runtime_head"
  else
    echo "app $tree/app/main.rt core std base encoding object runtime"
  fi
} > "$tree/crates"
(cd "$tree" && find . -name '*.rt' -print0 | sort -z | xargs -0 shasum -a 256) > "$out/tree.sums"

if [ -z "${ANTT_CACHE_DIR:-}" ]; then
  [ -d "$top/cache" ] || /bin/cp -cR /Volumes/StorSSD/rattle/antt-cache "$top/cache"
  export ANTT_CACHE_DIR=$top/cache
fi

slot=
take_slot() {
  while :; do
    for s in .buildlock .buildlock-b; do
      if mkdir "/Volumes/StorSSD/rattle/$s" 2>/dev/null; then slot=/Volumes/StorSSD/rattle/$s; return; fi
    done
    sleep 30
  done
}
release_slot() { [ -n "$slot" ] && rmdir "$slot" 2>/dev/null; slot=; }
trap release_slot EXIT INT TERM HUP

echo "$mode: waiting for a slot $(date '+%F %T')" | tee "$out/timeline"
take_slot
echo "$mode: took $slot $(date '+%F %T'), base $base" | tee -a "$out/timeline"
start=$(date +%s)
cd "$repo"
JOBS=2 BACKEND=backend-a64 SKIP_BACKEND_PROOF=1 WORK=$out/work nice -n 10 \
  /opt/homebrew/opt/coreutils/libexec/gnubin/timeout 14400 /usr/bin/time -l \
  /opt/homebrew/bin/bash bootstrap/stage0-cache.sh "$base" "$tree/crates" "$out/program" \
  > "$out/stage0.out" 2> "$out/stage0.err"
status=$?
release_slot
echo "$mode: stage0 status $status in $(($(date +%s) - start)) s, slot released $(date '+%F %T')" | tee -a "$out/timeline"
grep -E '^stage0-cache:' "$out/stage0.err" | head -3
grep -E 'maximum resident' "$out/stage0.err" | sed 's/^ */peak rss: /'
grep -E '^skipped ' "$out/stage0.err" | grep -E 'runtime|app' | head -20

if [ "$mode" = negative ]; then
  grep -v '^skipped ' "$out/stage0.err" | grep -iE 'error|mismatch|expected' | head -5
  if [ $status != 0 ]; then echo "negative: refused, as it must be"; exit 0; fi
  echo "negative: FAIL, the type error in launch.rt was accepted"
  exit 1
fi
if [ $status != 0 ]; then
  grep -v '^skipped ' "$out/stage0.err" | tail -20
  exit 1
fi
file "$out/program"
codesign -v "$out/program" && echo "codesign ok"
nice -n 10 "$out/program" > "$out/run.out" 2> "$out/run.err"
code=$?
grep -E '^(FAIL|objects|pairs|system_call_names)' "$out/run.out"
echo "$mode: program exited $code (42 wanted)"
ok=0
[ $code = 42 ] || ok=1
if [ "$asm" = x86 ]; then
  nice -n 10 "$out/program" macos > "$out/macos.out" 2> "$out/macos.err"
  mcode=$?
  cat "$out/macos.out"
  echo "x86: 'program macos' exited $mcode (42 wanted)"
  [ $mcode = 42 ] || ok=1
fi
if [ -f "$top/a64/run.out" ] && [ -f "$top/x86/run.out" ]; then keys || ok=1; fi
exit $ok
