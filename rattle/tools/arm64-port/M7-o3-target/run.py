# SPDX-License-Identifier: Apache-2.0
"""Builds the demo for arm64 macOS, and compares the code that the passes give with C's answers.

    run.py [WORK]     RATTLE_BIN names the compiler, as for tools/rattle-mac/build.sh.
"""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
tree = here.parents[2]
# Crates of proofs alone: what the compiler makes of a program needs none of them.
PROOFS = {"wide_run", "selected", "goal_lemmas", "std_lemmas"}
LIBRARY = {"core", "std"}

ORACLE = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
typedef uint64_t W; typedef uint32_t H; typedef int64_t I; typedef int32_t J;
static W difference(W a, W b) { return a < b ? b - a : a - b; }
static W sum_down(W n, W k) { W s = 0; n &= 1023; while (n) { s += n; s -= k; n--; } return s; }
static W many(W a, W b) {
  W v[40], p = b;
  for (int k = 0; k < 40; k++) p = v[k] = p + a - 0x123456789ABCull * (k + 1);
  for (int k = 0; k < 40; k++) b = k % 3 ? b + v[k] : b - v[k];
  return b;
}
static W narrow(W a, W b) { H r = (H)a + (H)b - 7; return (J)r < (J)(H)a ? r : (W)r + b; }
#define ANSWER(n, t, u, op) \
  static W answer##n(W a, W b) { return ((t)a op (t)b) + ((u)a op (u)b); }
ANSWER(0, W, H, ==) ANSWER(1, W, H, !=) ANSWER(2, W, H, <) ANSWER(3, W, H, <=) ANSWER(4, W, H, >)
ANSWER(5, W, H, >=) ANSWER(6, I, J, <) ANSWER(7, I, J, <=) ANSWER(8, I, J, >) ANSWER(9, I, J, >=)
"""


# The result comes back in X6. The second way of calling is the interface's: the return address is at SP.
CALLS = {"link": r"bl 1f", "stack": r"adr x17, 2f\n sub sp, sp, #8\n mov x16, sp\n str x17, [x16]\n b 1f"}
CALLER = r"""__asm__(".text\n.p2align 2\n_{name}:\n stp x29, x30, [sp, #-16]!\n {call}\n2: mov x0, x6\n"
  " ldp x29, x30, [sp], #16\n ret\n1: .long {words}\n");
extern W {name}(W, W);
"""


def crates(output):
    """The crates file of the demo, from the BUILD files."""
    rows = {}

    def rule(label):
        folder, _, name = label.lstrip("/").partition(":")
        name = name or folder.rsplit("/", 1)[-1]
        if name in LIBRARY or name in PROOFS or name.endswith("_theory"):
            return name if name in LIBRARY else None
        if name not in rows:
            text = (tree / folder / "BUILD.bazel").read_text()
            block, = (m[1] for m in re.finditer(r"^rattle_library\((.*?)^\)", text, re.M | re.S)
                      if f'name = "{name}"' in m[1])
            listed = re.search(r"deps = \[(.*?)\]", block, re.S)
            deps = [rule(d) for d in re.findall(r'"([^"]+)"', listed[1])] if listed else []
            rows[name] = (tree / folder / "src/lib.rt", ["core", *(d for d in deps if d)])
        return name

    passes = "//compiler/backend/codegen/optimizing/passes"
    ir = "//compiler/backend/codegen/optimizing/ir"
    names = [rule(label) for label in (
        "//tools/arm64-port/M7-o3-target/select:a64_select",
        f"{passes}/alloc:register_alloc", f"{passes}/share", f"{passes}/tails",
        f"{passes}/order:block_order", f"{ir}/equation_func",
        "//compiler/backend/codegen/optimizing/pages:fresh_pages",
        "//compiler/backend/arm64/encode:arm64_encode")]
    rows["demo"] = (here / "demo/main.rt", list(dict.fromkeys(["core", "std", *rows, *names])))
    output.write_text("".join(f"{n} {root} {' '.join(dict.fromkeys(deps))}\n"
                              for n, (root, deps) in rows.items()))


def main(work):
    crates(work / "demo.crates")
    subprocess.run([tree / "tools/rattle-mac/build.sh", work / "demo.crates", "-o", work / "demo",
                    "--jobs", "1"], check=True)
    out = subprocess.run([work / "demo"], check=True, text=True, capture_output=True).stdout
    asm, table, answers, spilled = [], [], 0, {}
    for line in out.splitlines():
        name, *numbers = line.split()
        if name == "low":
            continue
        if name in ("product", "spoiled"):
            print(line)
            continue
        if name == "answer":
            name, answers = f"answer{answers}", answers + 1
        spilled[name] = int(numbers[0])
        kinds = [part.split() for part in line.split("|")[1:]]
        for kind, words in zip(("link", "stack"), kinds):
            asm.append(CALLER.format(name=f"{kind}_{name}", words=",".join(words), call=CALLS[kind]))
            table.append(f'  {{"{name}", {name}, {kind}_{name}}},\n')
        print(f"{name}: {len(kinds[0])} words, {spilled[name]} moves to or from the stack")
    source = work / "check.c"
    source.write_text(ORACLE + "".join(asm) + "static struct { const char *n; W (*c)(W, W), (*r)(W, W); }"
                      " all[] = {\n" + "".join(table) + r"""};
int main(void) {
  W edge[] = {0, 1, 2, 7, 8, 1000, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0x100000000,
              0x7FFFFFFFFFFFFFFF, 0x8000000000000000, 0xFFFFFFFFFFFFFFFF};
  int n = sizeof edge / sizeof *edge, m = sizeof all / sizeof *all; long runs = 0;
  srandom(1);
  for (int f = 0; f < m; f++)
    for (int k = 0; k < 20000; k++) {
      W a = k < n * n ? edge[k / n] : (W)random() << 33 ^ (W)random() << 11 ^ random();
      W b = k < n * n ? edge[k % n] : k % 5 ? (W)random() << 33 ^ (W)random() << 11 ^ random() : a;
      if (all[f].n[0] == 's') a &= 1023;
      W want = all[f].c(a, b), got = all[f].r(a, b);
      if (want != got) { printf("%s(%llx, %llx) = %llx, not %llx\n", all[f].n, a, b, got, want); return 1; }
      runs++;
    }
  printf("%d functions, %ld runs agree with C\n", m, runs);
}
""")
    subprocess.run(["clang", "-arch", "arm64", "-O1", "-w", source, "-o", work / "check"], check=True)
    subprocess.run([work / "check"], check=True)
    if not spilled["many"]:
        raise SystemExit("`many` was to need the stack")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        path = Path(sys.argv[1]).resolve()
        path.mkdir(parents=True, exist_ok=True)
        main(path)
    else:
        with tempfile.TemporaryDirectory() as folder:
            main(Path(folder))
