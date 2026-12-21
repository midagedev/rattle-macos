#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
compiler=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
cd "$(dirname "$0")"
export ANTT=${ANTT:-"$PWD/../../../build/cargo-mac/release/antt"}
log=$(mktemp)
trap 'rm -f "$log"' EXIT
./check.sh "$compiler" 2>&1 | tee "$log"
if grep -Fq 'is left to the baseline generator' "$log"; then
    echo "Unexpected Quick fallback in core fixtures" >&2
    exit 1
fi
python3 -B compare-std.py "$compiler" --require-quick
python3 -B compare-std.py "$compiler" --require-quick --atomic --prove-fetch-add
