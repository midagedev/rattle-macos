#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Only the generated AnTT mounts are needed for these tests.
set -eu
cd "$(dirname "$0")/.."
export ANTT=${ANTT:-"$PWD/../../build/cargo-mac/release/antt"}
python3 -B M7-path/test_replay.py
python3 -B M7-replay/test_retained.py
python3 -B M7-validate/test_prelude.py
python3 -B M7-validate/test_validation.py
python3 -B M7-relocation-format/check.py --mutations
python3 -B M6-layout/check.py
env -u RATTLE_BIN python3 -B M7-arguments/check.py
for suite in inventory flags count shift-machine bitfield insert shifts immediate \
             imm-shared reuse logic-imm bool pack refinement fp fp-arith fp-imm fp-cond fp-ops simd lanes \
             bounds cas fetch-add rmw-sync arm-events arm-ob order exclusive lse \
             addends mir-step mir-edge blocks loop slots spill-set plan-check allocation \
             layout pages relax long-call pc-relative literal addressing products \
             ffi-result crossings scalar coalesce forward indexed pairs stride \
             stride-power absorb compose; do
  echo "::group::M7-$suite"
  (cd "M7-$suite"; python3 -B check.py)
  echo "::endgroup::"
done
echo "::group::M7-denotation"
python3 -B M7-denotation/test_dispatch.py
echo "::endgroup::"
echo "::group::M7-resolve"
python3 -B M7-resolve/check.py
python3 -B M7-resolve/check_lookup.py
python3 -B M7-unique-return/check.py
python3 -B M7-exit-claim/check.py
python3 -B M7-two-calls/check.py --mutations
python3 -B M7-verdict-link/test_tables.py
echo "::endgroup::"
echo "::group::M7-validate-leaf"
(cd M7-validate-leaf; "$ANTT" check -j 1 --no-cache src)
echo "::endgroup::"
echo "::group::M7-straightline"
(cd M7-straightline; "$ANTT" check -j 1 --no-cache src)
echo "::endgroup::"
echo "::group::M7-field-pack"
python3 -B M7-field-pack/check.py
echo "::endgroup::"
