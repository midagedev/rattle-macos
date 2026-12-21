#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Only the generated AnTT mounts are needed for these tests.
set -eu
cd "$(dirname "$0")/.."
export ANTT=${ANTT:-"$PWD/../../build/cargo-mac/release/antt"}
python3 -B M7-path/test_replay.py
python3 -B M6-layout/check.py
env -u RATTLE_BIN python3 -B M7-arguments/check.py
for suite in inventory flags count shift-machine bitfield insert shifts immediate imm-shared reuse logic-imm bool pack refinement fp fp-arith simd bounds cas fetch-add rmw-sync arm-events arm-ob order addends mir-step mir-edge blocks loop slots spill-set \
             plan-check allocation layout pages relax long-call products ffi-result compose; do
  echo "::group::M7-$suite"
  (cd "M7-$suite"; python3 -B check.py)
  echo "::endgroup::"
done
