#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Compile the native encoder source and exercise the field domains. The
# separate model and negative tests in ci.sh do not compile these probes.
set -eu
cd "$(dirname "$0")/.."
: "${RATTLE_BIN:?Set an absolute native compiler path}"
export ANTT=${ANTT:-"$PWD/../../build/cargo-mac/release/antt"}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
for suite in pc-relative literal exclusive addressing lse lanes fp-imm fp-cond fp-ops; do
  echo "Running native encoder probe M7-$suite"
  exe="$work/$suite"
  (cd "M7-$suite"; bash ../../rattle-mac/build.sh crates --self-link -o "$exe")
  codesign --verify "$exe"
  "$exe"
  if [ "$suite" = pc-relative ]; then
    python3 -B M7-pc-relative/check.py --linked "$exe"
  fi
done
