#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -eu
cd "$(dirname "$0")/.."
export ANTT=${ANTT:-"$PWD/../../build/cargo-mac/release/antt"}
case "$#" in
  0) native=no ;;
  1) [ "$1" = --native ] || exit 2; native=yes; : "${RATTLE_BIN:?Set an absolute compiler path}" ;;
  *) exit 2 ;;
esac
M7/ci.sh
for suite in branches conditions distances steps writes; do
  echo "Checking $suite"
  if [ "$native" = yes ] && [ "$suite" != branches ]; then
    /opt/homebrew/bin/bash "M7-$suite/check.sh" --rattle "$RATTLE_BIN"
  else
    (cd "M7-$suite"; "$ANTT" check -j 1 --no-cache src)
  fi
done
(cd M7-branches; python3 -B verify.py)
# instruction-step checks offset, frame-bytes checks frame-preservation.
for suite in instruction-step frame-bytes memory atomic reloc-compose; do
  echo "Checking $suite"
  (cd "M7-$suite"; python3 -B check.py)
done
for suite in ffi-contract darwin; do
  /opt/homebrew/bin/bash "M7-$suite/check.sh"
done
if [ "$native" = yes ]; then
  /opt/homebrew/bin/bash M7-relocations/check.sh --rattle "$RATTLE_BIN"
  python3 -B M7-arguments/check.py
  python3 -B M7-arguments/check.py --mixed
  python3 -B M7-arguments/check.py --pair
  python3 -B M7-arguments/check.py --address
  M7/encoders.sh
  python3 -B M7-path/check.py
fi
echo "M7 checks passed (native fixtures: $native)"
