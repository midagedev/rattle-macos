#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stage final ARM64 object coverage after enable-object.py, before hashing."""
from pathlib import Path
import sys


def stage(work):
    root = work / "tree/rattle"
    if (root / "../.git").exists() or root.resolve() != root or str(root) not in (work / "tree.crates").read_text():
        raise SystemExit("expected an isolated, repathed archive")
    if (root / "build/compiler/cli/source-hash/src/lib.rt").exists():
        raise SystemExit("stage before generating compiler_source")
    changes = {}

    def patch(name, old, new, count=1):
        path = root / "compiler" / name
        if path.resolve() != path:
            raise SystemExit(f"unexpected symlink: {path}")
        text = changes.get(path, path.read_text())
        if text.count(old) != count:
            raise SystemExit(f"expected {count} occurrence(s) of {old!r} in {path}")
        changes[path] = text.replace(old, new)

    native = "backend/codegen/src/native.rt"
    patch("backend/codegen/src/lib.rt", "pub use native::select_mac_object;",
          "pub use native::{MacReport, select_mac_object};")
    # Count only matched function bodies, excluding data, imports and
    # functions pruned before selection. Keep whole-program counts unchanged.
    patch(native, "    replace_units(&units, defs, limits)\n}",
          """    replace_units(&units, defs, limits, false).selected
}

#[derive(Drop)]
pub struct MacReport {
    pub selected: usize,
    pub local: usize,
    pub baseline: usize,
}

impl MacReport {
    pub fn empty() -> Self {
        MacReport { selected: 0, local: 0, baseline: 0 }
    }
}""")
    patch(native, "    pieces: &[crate::Piece], original: &object::Object, limits: limits::CompilationConfig,",
          """    pieces: &[crate::Piece], original: &object::Object, limits: limits::CompilationConfig,
    report: &mut MacReport,""")
    patch(native, "    replace_units(&units, &mut definitions, limits);",
          "    *report = replace_units(&units, &mut definitions, limits, true);")
    patch(native, "fn replace_units(crates: &[&crate::Unit], defs: &mut [Definition], limits: limits::CompilationConfig) -> usize {",
          """fn replace_units(
    crates: &[&crate::Unit], defs: &mut [Definition], limits: limits::CompilationConfig, per_object: bool,
) -> MacReport {""")
    patch(native, "    let mut count = 0;", """    if trace && per_object {
        eprintln!("native-object selection attempt begins (may be retried)");
    }
    let mut report = MacReport::empty();""")
    patch(native, """                            defs[*i] = Definition::new(def.declaration().clone(), Contents::Code(code));
                        }""", """                            defs[*i] = Definition::new(def.declaration().clone(), Contents::Code(code));
                            report.local += 1;
                        } else {
                            report.baseline += 1;
                        }""")
    patch(native, '                    if trace { eprintln!("native-arm64 frame {}", name); }',
          '''                    report.baseline += 1;
                    if trace { eprintln!("native-arm64 frame {}", name); }''')
    patch(native, "            count += 1;", "            report.selected += 1;")
    patch(native, "    count\n}", "    report\n}")

    # A complete selection replaces the previous report. Only the accepted
    # outer result is printed. The x64 path does not invoke the selector.
    objects = "backend/build/objects/src/lib.rt"
    patch(objects, "pub fn compile_mac(\n", "pub fn compile_mac(\n    report: &mut codegen::MacReport,\n")
    patch(objects, "limits, &mut workers, pool, true)", "limits, &mut workers, pool, true, report)")
    patch(objects, "        return optimize::compile(crate_id, crates, optimizer.budget, limits, workers, pool, false);",
          """        let mut unused = codegen::MacReport::empty();
        return optimize::compile(crate_id, crates, optimizer.budget, limits, workers, pool, false, &mut unused);""")
    opt = "backend/build/objects/src/optimize.rt"
    patch(opt, "    native_mac: bool,\n", "    native_mac: bool,\n    report: &mut codegen::MacReport,\n", 3)
    patch(opt, "limits, workers, pool, native_mac)", "limits, workers, pool, native_mac, report)", 4)
    patch(opt, "codegen::select_mac_object(&pieces, &object, limits)",
          "codegen::select_mac_object(&pieces, &object, limits, report)")

    cli = "cli/rattle/src/bodies.rt"
    patch(cli, "        let result = objects::compile_mac(\n",
          """        let mut report = codegen::MacReport::empty();
        let result = objects::compile_mac(
            &mut report,
""")
    patch(cli, "        return accepted(arguments, result);",
          """        let object = accepted(arguments, result)?;
        if arguments.wants_notes() {
            let total = report.selected + report.local + report.baseline;
            disk::note(&format!(
                "experimental ARM64 O3 object: {} selected, {} locally rewritten, {} baseline, {} total function bodies",
                report.selected, report.local, report.baseline, total
            ))?;
        }
        return Ok(object);""")
    for path, text in changes.items():
        path.write_text(text)


if __name__ == "__main__":
    stage(Path(sys.argv[1]).resolve())
