#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# ready-slot.sh WORK: builds a threaded generic program with the baseline (build.sh's default), and checks that
# every load of a table's ready slot comes before the loads of its other slots. RATTLE_BIN, STORE and JOBS are
# those of run.sh.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ $# = 1 ] || { echo "usage: $0 WORK" >&2; exit 2; }
mkdir -p "$1"
work=$(mktemp -d "$1/ready-slot.XXXXXXXX")
options=(--jobs "${JOBS:-2}")
[ -z "${STORE:-}" ] || options+=(--store "$STORE")
"$here/../../tools/rattle-mac/build.sh" "$here/ready-slot.crates" -o "$work/races" "${options[@]}"
python3 -B "$here/ready_slot.py" "$work/races"
