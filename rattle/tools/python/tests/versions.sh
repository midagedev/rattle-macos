#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# versions.sh VERSION...: runs the tests on each Python (3.9, 3.14t, ...), one after the other.
# uv finds or downloads them. The Pythons share one build cache, so each crate is built once.
# With RATTLE_NATIVE_DIST=DIR, the wheel in DIR is installed and tested, not the checkout.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export RATTLE_NATIVE_CACHE=${RATTLE_NATIVE_CACHE:-$work/cache}
if [ -n "${RATTLE_NATIVE_DIST:-}" ]; then
  RATTLE_NATIVE_DIST=$(cd "$RATTLE_NATIVE_DIST" && pwd)
  export RATTLE_NATIVE_DIST RATTLE_NATIVE_INSTALLED=1
fi
failed=0 summary=
for version in "$@"; do
  env=$work/env-$version
  # uv may take a free-threaded Python for a plain 3.14, so say which one.
  case $version in *t | 3.9 | 3.1[0-2]) request=$version ;; *) request=$version+gil ;; esac
  uv venv -q --seed --python "$request" "$env" || { summary+="$version: no such Python"$'\n'; failed=1; continue; }
  python=$env/bin/python
  if [ -n "${RATTLE_NATIVE_DIST:-}" ]; then
    uv pip install -q --python "$python" "$RATTLE_NATIVE_DIST"/rattle_native-*.whl || failed=1
  fi
  numpy="numpy $(uv pip install -q --only-binary :all: --python "$python" numpy 2> /dev/null &&
    "$python" -c 'import numpy; print(numpy.__version__)')" || numpy="no numpy"
  nice "$python" -B -m unittest discover -s "$here" > "$work/log" 2>&1 || { failed=1; cat "$work/log"; }
  summary+="$("$python" -VV | head -1 | cut -c 1-60), $numpy: $(tail -1 "$work/log"), $(grep '^Ran' "$work/log")"$'\n'
done
printf '\n%s' "$summary"
exit $failed
