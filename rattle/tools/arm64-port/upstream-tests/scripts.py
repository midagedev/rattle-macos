# SPDX-License-Identifier: Apache-2.0
"""Run upstream's logic_test scripts, unedited, against the native compiler and record them in suite.py's folder.

    scripts.py OUT [--only PATTERN] [--logic CACHE/logic-KEY]

OUT is the folder of a suite.py run, whose core crate this reuses. The scripts expect `rattle build`, `link`
and `verdict` to write an executable. For aarch64-macos those write a Mach-O object that the system's linker
finishes, so $RATTLE is a wrapper that does that link, also after each answer of `build --incremental`. --logic is the checked logic in tools/prove/rattle-prove's cache, for the scripts that prove something.
"""
import argparse
import fnmatch
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import suite

GNU = ":".join(f"/opt/homebrew/opt/{p}/libexec/gnubin" for p in ("coreutils", "findutils", "gawk", "gnu-sed", "grep"))
WRAPPER = r"""#!/opt/homebrew/bin/bash
# Runs the real compiler. When build, link or verdict wrote a Mach-O object, it links that as an executable.
real={rattle}
# The machine is shared, so every step gets one thread, whatever the script asks for.
words=() output= server= previous=
for word; do
  case $previous in
    --threads) previous=; continue ;;
    --output) [ "$word" = /dev/null ] || {{ output=$word; word=$word.unlinked; }} ;;
  esac
  previous=$word
  [ "$word" != --threads ] || continue
  [ "$word" != --incremental ] && [ "$word" != --watch ] || server=1
  words+=("$word")
done
words+=(--threads 1)
if [ "${{1-}}" = logic ] && [ -n "$output" ]; then
  # Most scripts check the same logic first, which takes minutes, so its output is kept by the step's words.
  key={logic}/$(printf '%s\n' "${{words[@]/#"$output".unlinked/OUTPUT}}" | sha256sum | cut -c 1-20)
  if [ ! -e "$key.done" ]; then
    "$real" "${{words[@]/%.unlinked/}}" || exit
    mkdir -p {logic} && rm -rf "$key" && /bin/cp -Rc "$output" "$key" && : > "$key.done"
    exit
  fi
  rm -rf "$output" && exec /bin/cp -Rc "$key" "$output"
fi
case ${{1-}} in build | link | verdict) ;; *) exec "$real" "${{words[@]/%.unlinked/}}" ;; esac
[ -n "$output" ] || exec "$real" "${{words[@]}}"

# finish: publishes what the compiler wrote, or takes away the last build as it did.
finish() {{
  if [ ! -e "$output.unlinked" ]; then rm -f "$output"; return; fi
  if [ "$(od -An -tx1 -N16 "$output.unlinked" | tr -d ' \n')" = cffaedfe0c0000010000000001000000 ]; then
    cc -arch arm64 "$output.unlinked" "{shim}" "{threads}" -o "$output"
  else
    cp -p "$output.unlinked" "$output"
  fi
}}
if [ -z "$server" ]; then
  "$real" "${{words[@]}}"
  status=$?
  finish || exit
  rm -f "$output.unlinked"
  exit $status
fi
"$real" "${{words[@]}}" | while read -r answer; do finish; echo "$answer"; done
exit "${{PIPESTATUS[0]}}"
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--only", action="append", default=[])
    parser.add_argument("--logic", type=Path)
    parser.add_argument("--timeout", type=int, default=1800)
    args = parser.parse_args()
    out = args.output.resolve()
    top = out / "source"
    rattle = Path(os.environ.get("RATTLE_BIN") or sys.exit("set RATTLE_BIN")).resolve()
    os.nice(10)
    targets = suite.evaluate(top)
    runner = suite.Runner(out, top, targets, rattle)
    core = runner.crate("library/core:core", ("interface", "codegen-interface", "object", "bodies", "export", "dev", "mir"))
    if not (top / "library").exists():
        shutil.copytree(suite.ROOT / "library", top / "library")
        for ending, kind in [("rti", "interface"), ("rtc", "codegen-interface"), ("rto", "object"),
                             ("rtb", "bodies"), ("rtg", "export"), ("rts", "dev"), ("rtm", "mir")]:
            shutil.copy(core / f"core.{kind}", top / "library/core" / f"core.{ending}")
    wrapper = out / "rattle-linked"
    wrapper.write_text(WRAPPER.format(rattle=rattle, logic=out / "logic-cache", shim=runner.runtime[0], threads=runner.runtime[1]))
    wrapper.chmod(0o755)
    hashes, roots = Path("/dev/null"), []
    if args.logic:
        hashes = args.logic.resolve() / "logic.hashes"
        for name, folder in (line.split() for line in (args.logic / "sets").read_text().splitlines()):
            where = args.logic.resolve() / "call-table" if folder == "@table" else suite.ROOT / folder
            roots += [name, where / "src"]
    failed = 0
    for label, t in targets.items():
        if t["kind"] != "logic_test" or not any(fnmatch.fnmatch(label, p) for p in args.only or ["*"]):
            continue
        if suite.excluded(t, "-")[0] == "skip":
            continue
        work = out / "cases" / re.sub(r"[^\w.]", "-", label)
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        env = dict(os.environ, RATTLE=str(wrapper), LOGIC_HASHES=str(hashes), TEST_TMPDIR=str(work),
                   PATH=f"{GNU}:/opt/homebrew/bin:{os.environ['PATH']}")
        script = (t["folder"] / t["program"]).relative_to(top)
        with (work / "log").open("wb") as log:
            try:
                code = subprocess.run([suite.BASH, script, work / "cache", *roots, *t.get("args", [])], cwd=top, env=env,
                                      stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                      timeout=args.timeout).returncode
            except subprocess.TimeoutExpired:
                code = f"timeout after {args.timeout} s"
        last = ((work / "log").read_text(errors="replace").strip().splitlines() or [""])[-1][:160]
        verdict = ("pass", "exit 0") if code == 0 else ("fail", f"exit {code}: {last}")
        failed += code != 0
        print(label, *verdict, flush=True)
        with (out / "scripts.tsv").open("a") as stream:
            print(label.split("/")[1].split(":")[0], label, "logic_test", "-", *verdict, sep="\t", file=stream)
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
