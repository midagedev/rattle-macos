# SPDX-License-Identifier: Apache-2.0
"""Run tidy.rt on straight-line leaves and compare both versions on the CPU."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import random
import subprocess
import tempfile

here = Path(__file__).resolve().parent
RET = 0xD65F03C0
RANDOM = 600

# O3 output of m6archive63 for leaves.rt in M7-straightline, before tidy.
KNOWN = {
    "sum64": ("8b010002 eb00005f 9a9f37e3 aa0303e4 aa0203e5 91001ca6 eb0500df 9a9f37e7 "
              "aa0703e8 aa0603e9 aa0903e0", 2),
    "sum32": ("2a0003e0 2a0103e1 8b010002 aa0203e3 aa0303e4 91001c85 aa0503e6 aa0603e7 aa0703e0", 4),
    "union32": ("2a0003e0 2a0103e1 4a010002 aa0203e3 2a030004 aa0403e5 aa0503e0", 2),
    "half": ("2a0103e1 d37cec22 aa0203e3 aa0303e4 9ac42405 aa0503e6 92403cc7 aa0703e8 "
             "aa0803e9 aa0903ea aa0a03e0", 4),
}


def leaf(rng):
    words, flags = [], False
    regs = list(range(6))
    r = lambda: rng.choice(regs[-3:] if rng.randrange(3) else regs)
    for _ in range(rng.randrange(1, 18)):
        d, n, m, sf = rng.randrange(18), r(), r(), rng.getrandbits(1) << 31
        kind = rng.randrange(14)
        if kind < 5:  # copies, with a preference for full ones
            w = (0xAA0003E0 if kind < 4 else 0x2A0003E0) | m << 16 | d
        elif kind == 5:
            w = 0x6B00001F | sf | n << 5 | m << 16
            flags = True
        elif kind == 6 and flags:
            w = 0x1A9F07E0 | sf | rng.randrange(14) << 12 | d
        elif kind == 7:
            w = rng.choice([0xD2800000, 0x92800000, 0xF2800000]) | rng.randrange(4) << 21
            d = r() if w >> 23 == 0x1E5 else d
            w |= rng.getrandbits(16) << 5 | d
        elif kind == 8:
            w = rng.choice([0x11000000, 0x51000000]) | sf | rng.getrandbits(13) << 10 | n << 5 | d
        elif kind == 9:
            w = rng.choice([0x92401C00, 0x12000C00, 0xB2401C00, 0x52000C00, 0xD2402C00,
                            0x93407C00, 0xD3407C00, 0x53001C00, 0xD37CEC00, 0x531D7000,
                            0xD344FC00, 0x13047C00, 0x5AC00800, 0xDAC00C00, 0xDAC01000,
                            0x5AC01000, 0x5AC00000]) | n << 5 | d
        else:
            w = rng.choice([0x0A000000, 0x0A200000, 0x2A000000, 0x2A200000, 0x4A000000,
                            0x0B000000, 0x4B000000, 0x1B007C00, 0x1AC02000, 0x1AC02400,
                            0x1AC02800]) | sf | m << 16 | n << 5 | d
            if rng.randrange(8) == 0 and w & 0x1F000000 == 0x0A000000:
                w |= 31 << 5
        words.append(w)
        if w & 0x7FE0FC1F != 0x6B00001F:
            regs = [x for x in regs if x != d] + [d]
    words.append(rng.choice([0xAA0003E0, 0x2A0003E0]) | r() << 16)
    return words


def compile_app(work, name, source):
    path = work/(name + ".rt")
    path.write_text(source)
    exe = work/name
    # Any released compiler will do. The pass itself is ordinary Rattle.
    subprocess.run([os.environ.get("RATTLE_MAC", "rattle-mac"), path, "-o", exe], check=True, timeout=600)
    return exe


def shorten(work, leaves, source=None):
    (work/"tidy.rt").write_text(source or (here/"tidy.rt").read_text())
    body = "".join("    show(&[" + ", ".join(f"{w:#x}u32" for w in ws + [RET]) + "]);\n" for ws in leaves)
    exe = compile_app(work, "host", "mod tidy;\nfn show(w: &[u32]) {\n    match tidy::tidy(w) {\n"
        "        Some(v) => { for x in &v { print!(\"{:x} \", *x); } println!(\"\"); }\n"
        "        None => { println!(\"-\"); }\n    }\n}\nfn main() -> u8 {\n" + body + "    0\n}\n")
    lines = subprocess.check_output([exe], text=True, timeout=60).splitlines()
    if len(lines) != len(leaves):
        raise ValueError((len(lines), len(leaves)))
    out = []
    for line, ws in zip(lines, leaves):
        new = ws if line == "-" else [int(x, 16) for x in line.split()][:-1]
        if line != "-" and (int(line.split()[-1], 16) != RET or len(new) >= len(ws)):
            raise ValueError(line)
        out.append(new)
    return out


def compare(work, before, after, small=False):
    """Return the first leaf that differs, or None. X0 to X17 start random, and below 32 if small."""
    asm = [".text", ".p2align 2"]
    for i, pair in enumerate(zip(before, after)):
        for tag, ws in zip("ab", pair):
            asm += [f"_{tag}{i}:"] + [f".long {w:#x}" for w in ws + [RET]]
    for tag in "ab":
        asm += [".section __DATA,__const", ".p2align 3", f".globl _{tag}s", f"_{tag}s:"]
        asm += [f".quad _{tag}{i}" for i in range(len(before))] + [".text"]
    asm += [".globl _enter", "_enter:", "stp x29, x30, [sp, #-16]!", "mov x29, sp", "mov x30, x0", "mov x16, x1"]
    asm += [f"ldp x{i}, x{i+1}, [x16, #{8*i}]" for i in range(0, 16, 2)]
    asm += ["ldp x16, x17, [x16, #128]", "blr x30", "ldp x29, x30, [sp], #16", "ret"]
    (work/"code.s").write_text("\n".join(asm) + "\n")
    (work/"run.c").write_text("""#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
extern void *const as[], *const bs[];
extern uint64_t enter(void *, uint64_t *);
int main(void) {
    static const uint64_t edge[] = {0, 1, ~0ull, 1ull << 63, 0xffffffffull, 1ull << 32, 0x80000000ull};
    srandom(7);
    for (int i = 0; i < %d; i++) for (int k = 0; k < 200; k++) {
        uint64_t r[18];
        for (int j = 0; j < 18; j++) r[j] = %d ? random() %% 32 : random() %% 3 == 0 ? edge[random() %% 7]
            : (uint64_t)random() << 42 ^ (uint64_t)random() << 21 ^ random();
        if (enter(as[i], r) != enter(bs[i], r)) { printf("%%d\\n", i); return 1; }
    }
    return 0;
}
""" % (len(before), small))
    subprocess.run(["cc", "-arch", "arm64", "-O1", "run.c", "code.s", "-o", "run"], cwd=work, check=True)
    done = subprocess.run([work/"run"], text=True, capture_output=True, timeout=60)
    if done.returncode not in (0, 1):
        raise ValueError(done)
    return int(done.stdout) if done.returncode else None


MUTANTS = {
    "stale copy": ("if full[r] == d { full[r] = r; }", ""),
    "W copy as X": ("if move_low(w) { low[d] = low[from]; }", "if move_low(w) { full[d] = from; low[d] = low[from]; }"),
    "X result kept by MOV W": ("f.keeps || (move_low(end) && w >> 31 == 1)", "f.keeps"),
    "zero extension dropped": ("move_low(w) && full & bit == 0", "move_low(w)"),
    "MOVK base dropped": ("if !f.keeps {\n                full", "if true {\n                full"),
    "flags dropped": ("if f.tests { flags = true; }", ""),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=22)
    args = parser.parse_args()
    rng = random.Random(args.seed)
    leaves = [[int(w, 16) for w in text.split()] for text, _ in KNOWN.values()]
    leaves += [leaf(rng) for _ in range(RANDOM)]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        after = shorten(work, leaves)
        for (name, (_, want)), old, new in zip(KNOWN.items(), leaves, after):
            print(f"{name}: {len(old)} -> {len(new)} words  " + " ".join(f"{w:08x}" for w in new))
            if len(new) != want:
                raise ValueError((name, len(new), want))
        wrong = compare(work, leaves, after)
        if wrong is not None:
            raise ValueError([wrong, *[[f"{w:08x}" for w in x[wrong]] for x in (leaves, after)]])
        print(f"{len(leaves)} leaves agree on 200 register files each, "
              f"{sum(map(len, leaves))} -> {sum(map(len, after))} words")
        source = (here/"tidy.rt").read_text()

        def survives(item):
            i, (name, (old, new)) = item
            if source.count(old) != 1:
                raise ValueError(name)
            own = work/f"mutant{i}"
            own.mkdir()
            changed = shorten(own, leaves, source.replace(old, new))
            return name if compare(own, leaves, changed) is None else None

        # Each mutant has its own directory. Keep the load modest.
        with ThreadPoolExecutor(3) as pool:
            alive = [name for name in pool.map(survives, enumerate(MUTANTS.items())) if name]
        if alive:
            raise ValueError(f"survived: {alive}")
        print(f"Rejected {len(MUTANTS)} changes to the pass")


if __name__ == "__main__":
    main()
