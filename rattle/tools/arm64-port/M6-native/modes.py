# SPDX-License-Identifier: Apache-2.0
"""Check the ARM64 CLI routing matrix and optionally exercise real two-crate outputs."""
import argparse
from pathlib import Path
import subprocess
import tempfile

arm = ["--target", "aarch64-macos"]
whole = ["-O3", "--whole-program"]
blocked = "native -O3 is unavailable for aarch64-macos"


def matrix(compiler, experiment, work):
    help_text = subprocess.run([compiler, '--help'], capture_output=True, text=True, check=True)
    objects = 'experimental object -O3 for aarch64-macos' in help_text.stdout + help_text.stderr
    merged = 'or --whole-program bodies' in help_text.stdout + help_text.stderr
    missing = work / "not-a-crate"
    out = work / "unexpected.o"
    count = 0

    def reject(step, flags, expected, *, unproved=True, actual=False):
        nonlocal count
        command = [compiler, step, "--crate-name", "app", "--output", out]
        if step == "build" and unproved:
            command.append("--unproved")
        inputs = [missing]
        if actual:
            here = Path(__file__).resolve().parent
            inputs = ["--library-crates", "core", f"core={here.parents[2]}/library/core/src/lib.rt",
                      f"app={here.parent}/M5-quick/constant.rt,core"]
        result = subprocess.run([*command, *flags, *inputs], capture_output=True, text=True,
                                stdin=subprocess.DEVNULL, timeout=15)
        if result.returncode <= 0 or expected not in result.stderr or out.exists():
            raise ValueError((step, flags, expected, result.returncode, result.stderr, out.exists()))
        count += 1

    # A valid build mode reaches the missing input. Unsupported modes must
    # refuse earlier, irrespective of target ordering or implicit host target.
    for step in ["build", "object", "verdict"]:
        for base in [arm + ["-O3"], ["-O3"] + arm, ["-O3"]]:
            for scope in [[], ["--whole-program"]]:
                for extra in [[], ["--no-fallback"], ["--profile", "missing.profile"]]:
                    reaches_input = experiment and step == "build" and scope and not extra
                    if experiment and objects and step == "object" and (merged or not scope) and not extra:
                        reaches_input = True
                    reject(step, base + scope + extra, str(missing) if reaches_input else blocked)

    for flag in ["--incremental", "--watch"]:
        reject("build", arm + whole + [flag], "takes neither")
    for options in [["--baseline", "-O3"], ["-O3", "--baseline"], ["-O3", "-O3"]]:
        reject("build", arm + options, "takes only one")
    for options, error in [
        (["--whole-program"], "needs `-O3`"),
        (["--baseline", "--whole-program"], "needs `-O3`"),
        (["--baseline", "--no-fallback"], "needs `-O3`"),
        (["--baseline", "--profile", "missing.profile"], "only -O3 takes"),
        (whole + ["--fuel", "1"], "only a dev build takes"),
        (["--baseline", "--fuel", "1"], "only a dev build takes"),
        (["-O2"], "expected `-O3`"),
        (["--quick"], "unknown option"),
        (["--baseline"], str(missing)),
        ([], str(missing)),
    ]:
        reject("build", arm + options, error)
    reject("build", arm + whole, "needs `--unproved`", unproved=False)
    reject("build", ["--target", "x86_64-linux"] + whole, "can't write code for")
    reject("verdict", arm + whole + ["--mir", "--logic-hashes", missing], str(missing))
    reject("object", arm + ["--baseline"], str(missing))
    reject("build", arm + whole + ["--no-fallback"], blocked, actual=True)
    if not experiment:
        reject("build", whole + arm, blocked, actual=True)
    print(compiler, count, "CLI routes checked", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("native", type=Path, help="compiler built with --m6-native-arm64")
    parser.add_argument("--mir", type=Path, help="optional --m6-mir-arm64 control")
    parser.add_argument("--guarded", type=Path, help="optional compiler without either M6 O3 flag")
    parser.add_argument("--artifacts", action="store_true",
                        help="run cross-crate mode, object and signed-link checks on the native compiler")
    parser.add_argument("--direct-o3", action="store_true",
                        help="require staged native O3 --executable support, implies --artifacts")
    parser.add_argument("--object-o3", action="store_true",
                        help="require staged native per-crate object -O3, implies --artifacts")
    parser.add_argument("--merged-o3", action="store_true", help="require whole-program O3 object output")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        for compiler, experiment in [(args.native, True), (args.mir, True), (args.guarded, False)]:
            if compiler:
                matrix(compiler.resolve(strict=True), experiment, Path(tmp))
        if args.artifacts or args.direct_o3 or args.object_o3 or args.merged_o3:
            from mode_artifacts import artifacts
            artifacts(args.native.resolve(strict=True), Path(tmp)/"modes", args.direct_o3, args.object_o3, args.merged_o3)
