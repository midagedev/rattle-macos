#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
# Test the ARM64 LLVM O3 route, including proof rejection on a reused output.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
build=$here/../../tools/rattle-mac/build.sh
lower=$here/../../tools/variant-b-llvm/mir2ll.py
[ $# = 1 ] || { echo "usage: $0 WORK" >&2; exit 2; }
mkdir -p "$1"
work=$(mktemp -d "$1/verified-llvm.XXXXXXXX")
work=$(cd "$work" && pwd)
mkdir -p "$work/math/src" "$work/math/proofs" "$work/app/src" "$work/app/proofs"
cat > "$work/app.crates" <<'EOF'
llvm_math math/src/lib.rt
llvm_app app/src/main.rt llvm_math
EOF
cat > "$work/math/src/lib.rt" <<'EOF'
#![targets("aarch64-macos")]
#[total]
pub fn affine(n: u32) -> u64
    ensures exact { result ≡ n * 3 + 7 }
{
    (n as u64) * 3 + 7
}
EOF
cat > "$work/app/src/main.rt" <<'EOF'
#![targets("aarch64-macos")]
#[total]
fn main() -> u8
    ensures { result ≡ 70 }
{
    if llvm_math::affine(21) == 70 { 70 } else { 1 }
}
EOF
for crate in math app; do
  cat > "$work/$crate/proofs/Lib.antt" <<'EOF'
from RattleGenerated.Prelude use ThisTarget
mod proofs ⦃this_target : ThisTarget⦄ where
from native.Nat use add_assoc
pub ruleset default_tactic = (add_assoc)
EOF
done

build_case() {
  "$build" "$work/app.crates" --lib none --jobs 2 --work "$work/build" -o "$work/app-bin" "$@"
}
run70() {
  local status=0
  "$1" || status=$?
  [ "$status" = 70 ] || { echo "expected exit 70, got $status" >&2; exit 1; }
}

# Existing baseline behavior, followed by the O3 flag on the same crate sources.
build_case --prove > "$work/baseline.log" 2>&1
run70 "$work/app-bin"
build_case --o3 > "$work/optimized.log" 2>&1
run70 "$work/app-bin"
grep -q 'the verdict holds' "$work/build/prove.log"
mir=$work/build/prove/app-bin.mir
report=$work/build/llvm/app-bin.report.json
python3 - "$mir" "$report" <<'PY'
import hashlib
import json
import sys
from pathlib import Path
mir, report = map(Path, sys.argv[1:])
result = json.loads(report.read_text())
assert result['verdict_mir']['sha256'] == hashlib.sha256(mir.read_bytes()).hexdigest()
assert result['verdict_mir']['crate_count'] == 2, result
assert not result['unsupported'], result
PY
printf 'PASS: proved whole-program LLVM O3, including two crates\n'

# Explicit arrays larger than 4096 elements have no per-element variant
# layout in the prototype. Check that their uniform layout is still emitted
# byte for byte from a verified MIR, including accesses near both ends.
mkdir -p "$work/array/src" "$work/array/proofs"
cp "$work/app/proofs/Lib.antt" "$work/array/proofs/Lib.antt"
printf 'llvm_array array/src/main.rt\n' > "$work/array.crates"
python3 - "$work/array/src/main.rt" <<'PY'
import sys
from pathlib import Path
values = [(index * 8191 + 17) % 65536 for index in range(4097)]
source = f'''#![targets("aarch64-macos")]
#[total]
fn lookup(index: usize) -> u64
    requires {{ index < 4097 }}
{{
    DATA[index] as u64
}}

#[total]
fn main() -> u8 {{
    if lookup(37) == {values[37]} && lookup(4096) == {values[-1]} {{ 70 }} else {{ 1 }}
}}

static DATA: [u16; 4097] = [
'''
source += '\n'.join('    ' + ', '.join(map(str, values[i:i + 16])) + ',' for i in range(0, len(values), 16))
Path(sys.argv[1]).write_text(source + '\n];\n')
PY
"$build" "$work/array.crates" --o3 --lib none --jobs 2 --work "$work/array-build" \
  -o "$work/array-bin" > "$work/array.log" 2>&1
run70 "$work/array-bin"
python3 - "$lower" "$work/array-build" <<'PY'
import re
import sys
from pathlib import Path
lower, build = map(Path, sys.argv[1:])
sys.path.insert(0, str(lower.parent))
import mirdec
mir = mirdec.load_verdict(build / 'prove/array-bin.mir')
static = next(item[2][1] for item in mir['declarations'] if item[1] == 'llvm_array::DATA')
assert static['initial'][0] == 'Aggregate' and static['initial'][3][0] == 'List'
expected = b''.join(((index * 8191 + 17) % 65536).to_bytes(2, 'little') for index in range(4097))
ir = (build / 'llvm/array-bin.ll').read_text().splitlines()
constant = next(line for line in ir if 'llvm_array::DATA' in line and 'internal constant' in line)
actual = bytes(map(int, re.findall(r'\bi8 (\d+)\b', constant)))
assert actual == expected
PY
printf 'PASS: verified large array constant has the expected LLVM byte layout\n'

# A variant without fields has an empty list in a constant, and still needs its tag. The status is the
# first check that fails, or 70.
mkdir -p "$work/enums/src" "$work/enums/proofs"
cp "$work/app/proofs/Lib.antt" "$work/enums/proofs/Lib.antt"
printf 'llvm_enums enums/src/main.rt\n' > "$work/enums.crates"
cat > "$work/enums/src/main.rt" <<'EOF'
#![dialect(Rust)]
#![targets("aarch64-macos")]

use core::mem::discriminant;

#[derive(PartialEq)]
enum Side { Left, Right }

#[derive(Clone, Copy)]
#[repr(u8)]
enum Class { Other, Vowel = 6, End = 200 }

#[derive(Clone, Copy)]
enum Gaps { Low = -5, High = 1000 }

#[repr(i8)]
enum Coded { Held(u8) = -3, Blank = 7 }

enum Niche { Flag(bool), First, Second }

static CLASSES: [Class; 4] = [Class::Other, Class::Vowel, Class::End, Class::Vowel];
static SAME: [Class; 9] = [Class::End; 9];
static GAPS: [Gaps; 2] = [Gaps::Low, Gaps::High];
static CODED: [Coded; 2] = [Coded::Held(1), Coded::Blank];
static NICHES: [Niche; 3] = [Niche::Flag(true), Niche::First, Niche::Second];
static DEEP: [Option<Option<bool>>; 3] = [None, Some(None), Some(Some(false))];
static MIXED: (u32, Side, Option<u8>) = (9, Side::Right, None);

fn main() -> u8 {
    let results = [
        Side::Left != Side::Right,
        CLASSES[0] as u8 == 0 && CLASSES[1] as u8 == 6 && CLASSES[2] as u8 == 200,
        SAME[8] as u8 == 200,
        GAPS[0] as i32 == -5 && GAPS[1] as i32 == 1000,
        matches!(CODED[0], Coded::Held(1)) && matches!(CODED[1], Coded::Blank),
        discriminant(&CODED[0]) != discriminant(&CODED[1]),
        matches!(NICHES[0], Niche::Flag(true)) && matches!(NICHES[1], Niche::First),
        matches!(NICHES[2], Niche::Second),
        matches!(DEEP[0], None) && matches!(DEEP[1], Some(None)),
        matches!(DEEP[2], Some(Some(false))),
        MIXED.0 == 9 && MIXED.1 == Side::Right && MIXED.2.is_none(),
    ];
    for index in 0..results.len() {
        if !results[index] {
            return index as u8 + 1;
        }
    }
    70
}
EOF
"$build" "$work/enums.crates" --o3 --lib none --jobs 2 --work "$work/enums-build" \
  -o "$work/enums-bin" > "$work/enums.log" 2>&1
run70 "$work/enums-bin"
printf 'PASS: constants keep the tags of variants without fields\n'

# A corrupt file must be rejected before any LLVM IR can be emitted.
python3 - "$mir" "$work/corrupt.mir" <<'PY'
import sys
from pathlib import Path
source, broken = map(Path, sys.argv[1:])
bytes_ = bytearray(source.read_bytes())
bytes_[0] ^= 1
broken.write_bytes(bytes_)
PY
if python3 "$lower" --verdict -o "$work/corrupt.ll" "$work/corrupt.mir" > "$work/corrupt.log" 2>&1; then
  echo 'FAIL: corrupt verdict MIR accepted' >&2
  exit 1
fi
[ ! -e "$work/corrupt.ll" ]
grep -q 'invalid verdict MIR checksum' "$work/corrupt.log"
printf 'PASS: corrupt verdict MIR refused\n'

# Change the implementation only; the original contract must fail, and a
# reused output/work path must contain neither the old executable nor LLVM IR.
python3 - "$work/math/src/lib.rt" <<'PY'
import sys
from pathlib import Path
source = Path(sys.argv[1])
source.write_text(source.read_text().replace('(n as u64) * 3 + 7', '(n as u64) * 2 + 7'))
PY
status=0
build_case --o3 > "$work/rejected.log" 2>&1 || status=$?
[ "$status" = 5 ]
[ ! -e "$work/app-bin" ] && [ ! -e "$mir" ] && [ ! -e "$work/build/llvm/app-bin" ] && [ ! -e "$report" ]
[ ! -e "$work/build/llvm.log" ]
printf 'PASS: false contract rejected before optimization; stale outputs removed\n'
printf 'Evidence: %s\n' "$work"
