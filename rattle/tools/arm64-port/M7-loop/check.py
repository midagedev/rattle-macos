# SPDX-License-Identifier: Apache-2.0
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

here = Path(__file__).resolve().parent
edge = here.parent / "M7-mir-edge"
cfg = json.loads((edge/"antt-project.json").read_text())
cfg["name"] = "ByteLoop"
cfg["mounts"] = {k: str((edge/v).resolve()) for k,v in cfg["mounts"].items()}
cfg["mounts"]["MirEdge"] = str(edge)
check = [os.environ["ANTT"], "check", "-j", "1", "--no-cache", "src"]
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root/"antt-project.json").write_text(json.dumps(cfg))
    src = root/"src"
    src.mkdir()
    shutil.copyfile(here.parent/"M7-mir-step/Lib.antt", src/"Increment.antt")
    body = (here/"Loop.antt").read_text()
    path = src/"Lib.antt"
    path.write_text(body)
    subprocess.run(check, cwd=root, check=True)
    for old, new, theorem in [
        ("test limit (inc x)", "test (inc x) limit", "step"),
        ("pc + 12)) lr", "pc + 16)) lr", "step"),
        ("Run n pc lr (x + 1) limit", "Run n pc lr x limit", "loop"),
    ]:
        if body.count(old) != 1:
            raise ValueError(old)
        path.write_text(body.replace(old, new))
        bad = subprocess.run(check, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if bad.returncode != 1 or f"in `{theorem}`" not in bad.stdout:
            raise ValueError(bad.stdout[:900])
        print("Rejected", new)

    import struct
    import sys
    sys.path.insert(0, str(here.parent/"M7-writes"))
    from measure import section

    asm = root/"loop.s"
    asm.write_text(""".text
.globl _count
_count:
    mov x6, x0
    mov x7, x1
Lagain:
    adds x6, x6, #1
    cmp x7, x6
    b.ge Lagain
    mov x0, x6
    ret
""")
    test = root/"test.c"
    test.write_text("""
#include <stdint.h>
extern uint64_t count(uint64_t, uint64_t);
int main(void) {
    for (unsigned limit = 0; limit < 255; ++limit)
        for (unsigned x = 0; x <= limit; ++x)
            if (count(x, limit) != limit + 1) return 1;
    return 0;
}
""")
    obj, exe = root/"loop.o", root/"test"
    subprocess.run(["clang", "-arch", "arm64", "-c", asm, "-o", obj], check=True)
    words = struct.unpack_from("<3I", section(obj.read_bytes()), 8)
    if words != (0xB10004C6, 0xEB0600FF, 0x54FFFFCA):
        raise ValueError(words)
    subprocess.run(["clang", "-arch", "arm64", test, obj, "-o", exe], check=True)
    subprocess.run([exe], timeout=15, check=True)
    print("32,640 native byte loops passed")
