# SPDX-License-Identifier: Apache-2.0
"""Admit the existing checked Bodies::program merge for ARM64 object builds."""
from pathlib import Path


def stage(work):
    root = work/"tree/rattle"
    if ((root/"../.git").exists() or root.resolve() != root
            or str(root) not in (work/"tree.crates").read_text()
            or (root/"build/compiler/cli/source-hash/src/lib.rt").exists()):
        raise SystemExit("expected an isolated archive before compiler_source generation")
    path = root/"compiler/cli/src/arguments.rt"
    if path.resolve() != path:
        raise SystemExit("unexpected arguments symlink")
    source = path.read_text()
    # Both routes call compile_mac. Keep all target, profile and fallback
    # restrictions, plus the separate guard for verdict-bearing commands.
    for before, after in [
        ("(matches!(self.step, Step::Object) && !self.is_whole_program)",
         "matches!(self.step, Step::Object)"),
        ("takes per-crate bodies and allows fallback.",
         "takes per-crate bodies or --whole-program bodies and allows fallback."),
        ("Only staged unproved build and per-crate object modes select ARM64.",
         "Only staged unproved build and object modes select ARM64."),
    ]:
        if source.count(before) != 1:
            raise SystemExit(f"review staged native object guard: {before}")
        source = source.replace(before, after)
    path.write_text(source)


if __name__ == "__main__":
    import sys
    stage(Path(sys.argv[1]).resolve())
