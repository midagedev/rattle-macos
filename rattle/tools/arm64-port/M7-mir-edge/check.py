# SPDX-License-Identifier: Apache-2.0
"""Check both conditional successors and exercise actual forward and backward branches."""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "M7-writes"))
from measure import section

cfg = json.loads((here/"antt-project.json").read_text())
cfg["mounts"] = {k: str((here/v).resolve()) for k, v in cfg["mounts"].items()}
source = (here/"src/Lib.antt").read_text()
cmd = [os.environ["ANTT"], "check", "-j", "1", "--no-cache", "src"]
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root/"antt-project.json").write_text(json.dumps(cfg))
    path = root/"src/Lib.antt"
    path.parent.mkdir()
    wide = path.with_name("Wide.antt")
    model = (here/"src/Wide.antt").read_text()
    wide.write_text(model)
    path.write_text(source)
    subprocess.run(cmd, cwd=root, check=True)
    for old, new in [("difference dst pc", "difference pc dst"),
                     ("s.pc + 4", "s.pc + 8"),
                     ("int_binary ge u32 (pos x) (pos y)", "int_binary ge u32 (pos y) (pos x)")]:
        if source.count(old) != 1:
            raise ValueError(old)
        path.write_text(source.replace(old, new))
        bad = subprocess.run(cmd, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if bad.returncode != 1 or "in `edge`" not in bad.stdout:
            raise ValueError(bad.stdout[:800])
        print(f"Rejected {new}")

    path.write_text(source)
    for old, new, proof in [
        ("(pos y) ge Hs", "(pos y) ge Ge", "unsigned"),
        ("x y lt Lt", "x y lt Lo", "signed"),
        ("cond taken dst", "cond taken s.pc", "transfer"),
    ]:
        if model.count(old) != 1:
            raise ValueError(old)
        wide.write_text(model.replace(old, new))
        bad = subprocess.run(cmd, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if bad.returncode != 1 or f"in `{proof}`" not in bad.stdout:
            raise ValueError(bad.stdout[:800])
        print("Rejected", new)

    asm = root/"edge.s"
    asm.write_text(""".text
.globl _forward, _backward
_forward:
    cmp x0, x1
    b.ge Lyes
    mov w0, #0
    ret
Lyes:
    mov w0, #1
    ret
_backward:
    cmp x0, x1
    b.ge Lyes
    mov w0, #0
    ret
""")
    test = root/"test.c"
    test.write_text("""
#include <stdint.h>
extern int forward(uint64_t, uint64_t), backward(uint64_t, uint64_t);
int main(void) {
    uint32_t v[] = {0, 1, 2, INT32_MAX, 0x80000000u, UINT32_MAX-1, UINT32_MAX};
    for (int i=0; i<7; ++i)
        for (int j=0; j<7; ++j) {
            int expected = v[i] >= v[j];
            if (forward(v[i],v[j]) != expected || backward(v[i],v[j]) != expected)
                return 1;
        }
    return 0;
}
""")
    obj, exe = root/"edge.o", root/"test"
    subprocess.run(["clang", "-arch", "arm64", "-c", asm, "-o", obj], check=True)
    words = struct.unpack("<10I", section(obj.read_bytes()))
    if (words[1], words[7]) != (0x5400006A, 0x54FFFFAA):
        raise ValueError("unexpected B.GE displacement")
    subprocess.run(["clang", "-arch", "arm64", test, obj, "-o", exe], check=True)
    subprocess.run([exe], timeout=10, check=True)
    print("98 native comparisons passed for B.GE +12 and -12")

    # Independent C comparisons on the same bits, with both signednesses.
    assembly = [".text"]
    declarations, checks = [], []
    for ty, conditions in [
        ("int64_t", ("eq", "ne", "ge", "lt", "gt", "le")),
        ("uint64_t", ("eq", "ne", "hs", "lo", "hi", "ls")),
    ]:
        for op, cc in zip(("==", "!=", ">=", "<", ">", "<="), conditions):
            for direction in ("forward", "back"):
                name = f"cmp_{ty}_{cc}_{direction}"
                label = "L_" + name
                target = [label + ":", "mov w0, #1", "ret"]
                if direction == "back":
                    assembly.extend(target)
                assembly.extend([f".globl _{name}", f"_{name}:", "cmp x0, x1",
                                 f"b.{cc} {label}", "mov w0, #0", "ret"])
                if direction == "forward":
                    assembly.extend(target)
                declarations.append(f"extern int {name}({ty}, {ty});")
                checks.append(f"if ({name}(({ty})v[i], ({ty})v[j]) != "
                              f"(({ty})v[i] {op} ({ty})v[j])) return {len(checks)+1};")
    asm.write_text("\n".join(assembly) + "\n")
    test.write_text("#include <stdint.h>\n" + "\n".join(declarations) + """
int main(void) {
    uint64_t v[] = {0, 1, 2, INT64_MAX-1, INT64_MAX, UINT64_C(1)<<63,
                    (UINT64_C(1)<<63)+1, UINT64_MAX-1, UINT64_MAX};
    for (unsigned i=0; i<9; ++i)
        for (unsigned j=0; j<9; ++j) {
""" + "\n".join(checks) + """
        }
    return 0;
}
""")
    subprocess.run(["clang", "-arch", "arm64", test, asm, "-o", exe], check=True)
    subprocess.run([exe], timeout=10, check=True)
    print(f"{len(checks)*81} signed and unsigned native 64-bit comparisons passed")
