#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# check.sh OUT [--slow]: see README.md. RATTLE is the compiler and ANTT the prover. It fails on any surprise.
set -euo pipefail
[ $# -ge 1 ] || { echo "usage: RATTLE=... ANTT=... $0 OUT [--slow]" >&2; exit 2; }
: "${RATTLE:?the compiler}" "${ANTT:?the prover}"
exec python3 -B "$(dirname "$0")/prove.py" "$@"
