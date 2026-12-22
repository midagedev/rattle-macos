# SPDX-License-Identifier: Apache-2.0
"""Compare the words and the chip's decoder with clang and with this Mac.

clang assembles the mnemonics of each form, and AnTT checks that `words_of` gives those words. Then each
sequence runs here from many states, and AnTT checks that the decoder goes to the same state. A form without
states, such as one with SP, has only its words checked. Div has a loop, so its answers are checked here."""
import itertools
import os
from pathlib import Path
import re
import subprocess

S = {"zero": 0, "-zero": 1 << 31, "one": 0x3F800000, "-1.5": 0xBFC00000, "least": 1, "-subnormal": 0x807FFFFF, "largest": 0x7F7FFFFF,
     "inf": 0x7F800000, "-inf": 0xFF800000, "quiet": 0x7FC00001, "-quiet": 0xFFC00002, "signaling": 0x7F800003, "-signaling": 0xFF800004}
D = {"zero": 0, "-zero": 1 << 63, "one": 0x3FF0000000000000, "-1.5": 0xBFF8000000000000, "least": 1, "-subnormal": 0x800FFFFFFFFFFFFF,
     "largest": 0x7FEFFFFFFFFFFFFF, "inf": 0x7FF0000000000000, "-inf": 0xFFF0000000000000, "quiet": 0x7FF8000000000001,
     "-quiet": 0xFFF8000000000002, "signaling": 0x7FF0000000000003, "-signaling": 0xFFF0000000000004}
# Values that round or convert in different ways.
S_MORE = [0x3EAAAAAB, 0x3F000000, 0x3FC00000, 0x40200000, 0xBF000000, 0xBE99999A, 0x4B000001, 0x5EFFFFFF, 0x5F000000, 0xDF000000, 0xDF000001, 0x5F800000,
          0x3F800001, 0xBF7FFFFF]
D_MORE = [0x3FD5555555555555, 0x3FE0000000000000, 0x4004000000000000, 0xBFE0000000000000, 0xBFD3333333333333, 0x4330000000000001, 0x43DFFFFFFFFFFFFF,
          0x43E0000000000000, 0xC3E0000000000000, 0xC3E0000000000001, 0x43F0000000000000, 0x3FF0000010000000, 0x3FF0000030000000, 0x47EFFFFFF0000000,
          0x380FFFFFFFFFFFFF, 0x36A0000000000000, 0x3690000000000000, 0x7FF8000020000001, 0x7FF0000000000001]
WORDS = [0, 1, 5, 2 ** 24 + 1, 2 ** 53 + 1, 2 ** 53 + 3, 2 ** 63 - 1, 2 ** 63, 2 ** 63 + 1, 2 ** 64 - 1, 2 ** 64 - 2 ** 24 - 1, 0x123456789ABCDEF0]
JUNK = 0xDEADBEEF << 32  # above a single in its register
HIGH = 0x0123456789ABCDEF << 64  # above the low half
PRECISIONS = (("Single", "s", [v | JUNK for v in S.values()], [v | JUNK for v in S_MORE]), ("Double", "d", list(D.values()), D_MORE))


def cases():
    """(form, lines, states), where a state gives some X and V registers and NZCV."""
    for r, x in (("Rax", 6), ("R15", 27)):
        yield f"ToXmm Xmm1 {r}", [f"fmov d1, x{x}"], [{"x": {x: w}, "v": {1: HIGH}} for w in WORDS]
        yield f"FromXmm Double {r} Xmm1", [f"fmov x{x}, d1"], [{"x": {x: 7}, "v": {1: HIGH + w}} for w in WORDS]
        yield f"FromXmm Single {r} Xmm1", [f"fmov w{x}, s1"], [{"x": {x: 2 ** 64 - 1}, "v": {1: HIGH + w}} for w in WORDS]
    for p, c, special, more in PRECISIONS:
        pairs = [{"v": {1: HIGH + a, 7: HIGH + b}} for a, b in itertools.product(special, special)]
        pairs += [{"v": {1: HIGH + a, 7: HIGH + b}} for a, b in zip(more, more[1:] + more[:1])]
        for op in ("Add", "Sub", "Mul", "Div"):
            yield f"Float FloatOp.{op} {p} Xmm1 Xmm7", [f"f{op.lower()} {c}1, {c}1, {c}7"], pairs
        single = [{"v": {1: HIGH + 5, 7: HIGH + a}} for a in special + more]
        for op, name in (("FloatOp.Sqrt", "sqrt"), ("(FloatOp.Round TiesEven)", "rintn"), ("(FloatOp.Round TowardNegative)", "rintm"),
                         ("(FloatOp.Round TowardPositive)", "rintp"), ("(FloatOp.Round TowardZero)", "rintz")):
            yield f"Float {op} {p} Xmm1 Xmm7", [f"f{name} {c}1, {c}7"], single
        yield f"Ucomis {p} Xmm1 Xmm7", [f"fcmp {c}1, {c}7", "csetm x16, vs", "axflag", "rmif x16, #0, #9"], [
            {**s, "x": {16: 5}, "f": k % 16} for k, s in enumerate(pairs)]
        for r, x in (("Rax", 6), ("R15", 27)):
            yield f"IntToFloat {p} Xmm1 {r}", [f"scvtf {c}1, x{x}"], [{"x": {x: n}, "v": {1: HIGH}} for n in WORDS]
            yield f"FloatToInt {p} {r} Xmm7", [
                f"fcvtzs x{x}, {c}7", f"eor x17, x{x}, #0x7fffffffffffffff", "clz x17, x17", "lsr x17, x17, #6", f"add x{x}, x{x}, x17",
                f"fcmeq {c}16, {c}7, {c}7"] + (["fmov w16, s16", "sxtw x16, w16"] if c == "s" else ["fmov x16, d16"]) + [
                f"and x{x}, x{x}, x16", "mov x17, #0x8000000000000000", "bic x17, x17, x16", f"orr x{x}, x{x}, x17"], [
                {"x": {x: 3, 16: 1, 17: 2}, "v": {7: HIGH + a, 16: HIGH + 9}} for a in special + more]
        few = special[:4] + special[7:]
        yield f"MulAdd {p} Xmm3 Xmm1 Xmm2", [f"fmadd {c}3, {c}1, {c}2, {c}3"], [
            {"v": {1: a, 2: b, 3: HIGH + z}} for a, b, z in itertools.product(few, few, few)] + [
            {"v": {1: more[-2], 2: more[-1], 3: more[-2]}}]
    yield "FloatToFloat Double Xmm1 Xmm7", ["fcvt d1, s7"], [{"v": {1: HIGH, 7: HIGH + a}} for a in PRECISIONS[0][2] + PRECISIONS[0][3]]
    yield "FloatToFloat Single Xmm1 Xmm7", ["fcvt s1, d7"], [{"v": {1: HIGH, 7: HIGH + a}} for a in PRECISIONS[1][2] + PRECISIONS[1][3]]


MEMORY = [(i * 37 + (i >> 3)) % 256 for i in range(256)]
MEMORY[200:208] = MEMORY[100:108]


def wide_cases():
    """YMM15 is V30, and V31 above it."""
    part = lambda at, n: int.from_bytes(bytes(MEMORY[at:at + n]), "little")
    old = {28: 1 << 127, 29: 3, 30: part(200, 16) << 1, 31: (1 << 128) - 5}
    for r, x, offset, text in (("Rax", 6, 0, "pos 0"), ("R15", 27, 48, "pos 48"), ("Rax", 6, -16, "negsuc 15"), ("R15", 27, -1024, "negsuc 1023"),
                               ("Rax", 6, 1008, "pos 1008")):
        a = f"(record {{ base = {r}; offset = {text} }})"
        places = [{"m": {x: at - offset}, "v": old} for at in (32, 64, 101, 224)]
        yield f"LoadWide {a}", [f"ldp q30, q31, [x{x}, #{offset}]"], places
        yield f"StoreWide {a}", [f"stp q30, q31, [x{x}, #{offset}]"], [{**s, "store": True} for s in places]
        lines = [f"ldp q28, q29, [x{x}, #{offset}]", "cmeq v30.2d, v30.2d, v28.2d", "cmeq v31.2d, v31.2d, v29.2d"]
        yield f"EqualWide {a}", lines, [{"m": {x: 101 - offset}, "v": {30: part(101, 16) ^ (k & 1) ^ (k >> 1 & 1) << 127,
                                                                    31: part(117, 16) ^ (k >> 2 & 1) << 63 ^ (k >> 3) << 64}} for k in range(16)]
    for r, x in (("Rax", 6), ("R15", 27)):
        yield f"SignsWide {r}", [
            "ushr v28.2d, v30.2d, #63", "ushr v29.2d, v31.2d, #63", "fmov x16, d28", "mov x17, v28.d[1]", "orr x16, x16, x17, lsl #1", "fmov x17, d29",
            "orr x16, x16, x17, lsl #2", "mov x17, v29.d[1]", f"orr x{x}, x16, x17, lsl #3"], [
            {"x": {x: 99}, "v": {30: sum((2 ** 63 * (k >> i & 1) + (2 ** 63 - 1) * (j + i & 1)) << 64 * i for i in (0, 1)),
                                 31: sum((2 ** 63 * (k >> i + 2 & 1) + (2 ** 63 - 1) * (j + i & 1)) << 64 * i for i in (0, 1))}} for k in range(16) for j in (0, 1)]
    for n in (1, 7):
        yield f"SpreadWide Xmm{n}", [f"dup v30.2d, v{n}.d[0]", f"dup v31.2d, v{n}.d[0]"], [{"v": {**old, n: HIGH + w}} for w in WORDS]
    yield "ClearHighHalves", ["nop"], [{"v": old}]


def integer_cases():
    """Rax is X6, Rcx X3, Rdx X2 and R15 X27."""
    some = [0, 1, 0x7F, 0x80, 0xFFFF8000, 2 ** 63 - 1, 2 ** 63, 2 ** 64 - 1, 0x123456789ABCDEF0]
    one = [{"x": {6: a, 16: 7, 17: 9}, "f": k % 16} for k, a in enumerate(some)]
    two = [{"x": {6: a, 27: b, 16: 7, 17: 9}, "f": (3 * j + k) % 16} for j, a in enumerate(some) for k, b in enumerate(some)]
    both = lambda op, reg, *after: (f"Alu {op} Rax (Reg R15)", [reg, *after], two)
    yield both("Add", "adds x6, x6, x27", "cfinv")
    yield both("Sub", "subs x6, x6, x27")
    yield both("Cmp", "subs xzr, x6, x27")
    yield both("And", "ands x6, x6, x27")
    yield both("Or", "orr x6, x6, x27", "tst x6, x6")
    yield both("Xor", "eor x6, x6, x27", "tst x6, x6")
    yield "Alu Adc Rax (Reg R15)", ["cfinv", "adcs x6, x6, x27", "cfinv"], two
    yield both("Sbb", "sbcs x6, x6, x27")
    yield "Imul Rax (Reg R15)", ["mul x6, x6, x27"], two
    yield "Mul R15", ["umulh x16, x6, x27", "mul x6, x6, x27", "mov x2, x16"], two
    yield "Idiv R15", ["sdiv x16, x6, x27", "msub x2, x16, x27, x6", "mov x6, x16"], two
    for op, number, lines in (("Add", "pos 4095", ["adds x6, x6, #4095", "cfinv"]), ("Add", "negsuc 0", ["subs x6, x6, #1", "cfinv"]),
                              ("Add", "pos 65536", ["adds x6, x6, #16, lsl #12", "cfinv"]), ("Sub", "pos 5", ["subs x6, x6, #5"]),
                              ("Sub", "negsuc 4", ["adds x6, x6, #5"]), ("Cmp", "pos 0", ["cmp x6, #0"]),
                              ("Cmp", "negsuc 65535", ["cmn x6, #16, lsl #12"]), ("Cmp", "pos 65537", ["mov x17, #1", "movk x17, #1, lsl #16", "cmp x6, x17"]),
                              ("And", "pos 255", ["mov x17, #255", "ands x6, x6, x17"]), ("Xor", "negsuc 0", ["mov x17, #-1", "eor x6, x6, x17", "tst x6, x6"]),
                              ("Or", "pos 0", ["orr x6, x6, xzr", "tst x6, x6"]), ("Adc", "pos 0", ["cfinv", "adcs x6, x6, xzr", "cfinv"]),
                              ("Sbb", "negsuc 65536", ["mov x17, #-65537", "sbcs x6, x6, x17"])):
        yield f"Alu {op} Rax (Imm ({number}))", lines, one
    for width, size in (("Bits8", "b"), ("Bits16", "h"), ("Bits32", "w"), ("Bits64", "")):
        yield f"ZeroExtend Rax {width}", [f"ubfm x6, x6, #0, #{dict(b=7, h=15, w=31).get(size, 63)}"], one
        yield f"SignExtend Rax {width}", [f"sbfm x6, x6, #0, #{dict(b=7, h=15, w=31).get(size, 63)}"], one
        reg = "x6" if size == "" else "w6"
        for offset, text in ((16, "pos 16"), (-8, "negsuc 7")):
            a = f"(record {{ base = R15; offset = {text} }})"
            name = "r" if offset > 0 else "ur"
            kind = size.replace("w", "")
            places = [{"m": {27: 64 - offset}, "x": {6: v}} for v in some[-3:]]
            yield f"Load Rax {width} {a}", [f"ld{name}{kind} {reg}, [x27, #{offset}]"], places
            yield f"Store {width} {a} Rax", [f"st{name}{kind} {reg}, [x27, #{offset}]"], [{**s, "store": True} for s in places]
    far = "(record { base = R15; offset = pos 65537 })"
    yield f"Load Rax Bits32 {far}", ["mov x17, #1", "movk x17, #1, lsl #16", "ldr w6, [x27, x17]"], [{"m": {27: 40 - 65537}, "x": {6: 1}}]
    near = "(record { base = R15; offset = pos 8 })"
    yield f"Mov Rax (Mem {near})", ["ldr x6, [x27, #8]"], [{"m": {27: 32}}]
    yield f"Alu Sub Rax (Mem {near})", ["ldr x17, [x27, #8]", "subs x6, x6, x17"], [{"m": {27: 32}, "x": {6: v}} for v in some]
    for c, wrong, f in (("Equal", "ne", 0), ("Below", "hs", 1), ("Above", "ls", 2), ("Less", "ge", 3), ("LessOrEqual", "gt", 4), ("Parity", "vc", 5)):
        yield f"Set {c} Rax", [f"csinc w17, wzr, wzr, {wrong}", "bfi x6, x17, #0, #8"], [{"x": {6: some[-1], 17: 3}, "f": k} for k in range(16)]
    yield "Cqo", ["asr x2, x6, #63"], one
    for op, name in (("Shl", "lsl"), ("Shr", "lsr"), ("Sar", "asr")):
        yield f"Shift {op} Rax", [f"{name} x6, x6, x3"], [{"x": {6: a, 3: n}} for a in some for n in (0, 1, 63, 64, 70)]
        for n in (0, 1, 13, 63, 64):
            yield f"ShiftImm {op} Rax {n}", [f"{name} x6, x6, #{n % 64}"], one
    for n in (0, 7, 63):
        yield f"Rorx Rax {n}", [f"extr x6, x6, x6, #{n}"], one
    counts = [{"x": {27: a}, "v": {16: HIGH + 9}} for a in some]
    yield "Bits Popcnt Rax R15", ["fmov d16, x27", "cnt v16.8b, v16.8b", "addv b16, v16.8b", "fmov x6, d16"], counts
    yield "Bits Lzcnt Rax R15", ["clz x6, x27"], counts
    yield "Bits Tzcnt Rax R15", ["rbit x17, x27", "clz x6, x17"], counts
    yield "Lea Rax (record { base = R15; offset = pos 4097 })", ["add x6, x27, #1, lsl #12", "add x6, x6, #1"], two[:9]
    yield "LeaWide Rax 0x80000001", ["mov x16, #1", "movk x16, #0x8000, lsl #16", "add x6, x6, w16, sxtw"], one
    yield "Pause", ["isb"], one[:1]
    yield "JumpIndirect Rax", ["br x6"], []
    yield "Ud2", ["udf #0"], []
    # SP, which the runs here don't change.
    yield "Mov Rbp (Reg Rsp)", ["mov x29, sp"], []
    yield "Mov Rsp (Reg Rbp)", ["mov sp, x29"], []
    yield "Alu Sub Rsp (Imm (pos 32))", ["subs x16, sp, #32", "mov sp, x16"], []
    yield "Alu Add Rsp (Imm (pos 32))", ["adds x16, sp, #32", "mov sp, x16", "cfinv"], []
    yield "Alu Cmp Rsp (Reg Rax)", ["cmp sp, x6"], []
    yield "Lea Rax (record { base = Rsp; offset = pos 8 })", ["add x6, sp, #8"], []
    yield "Load Rax Bits64 (record { base = Rsp; offset = pos 8 })", ["mov x16, sp", "ldr x6, [x16, #8]"], []
    for r, x in (("R15", 27), ("Rax", 6)):
        states = [{"x": {2: high, 6: low, x: d}} for high in (0, 1, 5, 2 ** 63, 2 ** 64 - 2) for low in some for d in some
                  if high < d and (x == 27 or d == low)]
        yield f"Div {r}", [
            "tst x2, x2", "b.eq . + 48", f"mov x17, x{x}", "mov x16, #64", "adds x6, x6, x6", "adcs x2, x2, x2", "ccmp x2, x17, #2, lo", "b.lo . + 8",
            "sub x2, x2, x17, uxtx", "adcs x6, x6, xzr", "subs x16, x16, #1", "b.ne . - 28", "b . + 16", f"udiv x16, x6, x{x}",
            f"msub x2, x16, x{x}, x6", "mov x6, x16"], states, lambda s, x=x: dict(zip((6, 2), divmod((s[2] << 64) + s[6], s[x])))


SAVED = [f"stp x{i}, x{i + 1}, [sp, #-16]!" for i in range(19, 31, 2)] + [f"stp d{i}, d{i + 1}, [sp, #-16]!" for i in range(8, 16, 2)]
BACK = [f"ldp {a}, [sp], #16" for a in ([f"d{i}, d{i + 1}" for i in range(14, 7, -2)] + [f"x{i}, x{i + 1}" for i in range(29, 18, -2)])]
GENERAL = [i for i in range(1, 30) if i != 18]


def function(k, lines):
    """Loads the state at x0, runs the lines between two labels, and stores the state."""
    q = [f"{{}} q{i}, q{i + 1}, [x0, #{256 + 16 * i}]" for i in range(0, 32, 2)]
    return "\n".join(
        [f".globl _case{k}", ".p2align 2", f"_case{k}:"] + SAVED + ["sub sp, sp, #16", "str x0, [sp]", "ldr x1, [x0, #768]", "msr nzcv, x1"]
        + [a.format("ldp") for a in q] + [f"ldr x{i}, [x0, #{8 * i}]" for i in GENERAL] + ["ldr x0, [x0]", f"begin{k}:"] + lines
        + [f"finish{k}:", "str x0, [sp, #8]", "ldr x0, [sp]"] + [f"str x{i}, [x0, #{8 * i}]" for i in GENERAL] + [a.format("stp") for a in q]
        + ["mrs x1, nzcv", "str x1, [x0, #768]", "ldr x1, [sp, #8]", "str x1, [x0]", "add sp, sp, #16"] + BACK + ["ret"])


C = """
#include <stdint.h>
#include <stdio.h>
#include <string.h>
struct state { uint64_t x[32]; unsigned __int128 v[32]; uint64_t nzcv, pad; };
_Alignas(64) unsigned char memory[256];
%s
static void (*cases[])(struct state *) = { %s };
int main(void) {
  uint64_t fpcr; __asm__("mrs %%0, fpcr" : "=r"(fpcr));
  printf("%%llu %%llu\\n", (unsigned long long)fpcr, (unsigned long long)(uintptr_t)memory);
  unsigned k, n, at; char kind; unsigned long long low, high;
  while (scanf("%%u %%u", &k, &n) == 2) {
    struct state s; memset(&s, 0, sizeof s);
    for (int i = 0; i < 256; i++) memory[i] = (unsigned char)(i * 37 + (i >> 3));
    memcpy(memory + 200, memory + 100, 8);
    while (n--) {
      scanf(" %%c %%u %%llu %%llu", &kind, &at, &high, &low);
      if (kind == 'x') s.x[at] = low;
      if (kind == 'm') s.x[at] = low + (uintptr_t)memory;
      if (kind == 'v') s.v[at] = (unsigned __int128)high << 64 | low;
      if (kind == 'f') s.nzcv = low << 28;
    }
    cases[k](&s);
    for (int i = 0; i < 30; i++) printf("%%llu ", (unsigned long long)s.x[i]);
    for (int i = 0; i < 32; i++) printf("%%llu %%llu ", (unsigned long long)(s.v[i] >> 64), (unsigned long long)s.v[i]);
    printf("%%llu ", (unsigned long long)(s.nzcv >> 28));
    for (int i = 0; i < 256; i++) printf("%%02x", memory[i]);
    printf("\\n");
  }
}
"""

ANTT = """-- What clang and this Mac give.
from Prim.Native.Nat use ℕ, zero, suc, ◌+◌, ◌*◌, ◌/◌, ◌%◌, ◌^◌, ◌-◌
from native.Bool use eqb, leb, ltb
from native.List use get_or
from std.Bool use Bool, cond, true, false, ◌&&◌
from std.List use List, [], ◌++◌, ◌∷◌
from std.Option use Option, some, none
from std.Path use ◌≡◌, refl
from RattleIntegers.Integer use pos, negsuc
from RattleFunction.Processor use Cpu
from Rattle.assembler.specs.Arm64 use Nzcv, Registers, act
from Rattle.assembler.specs.Encoding use words_of
from Rattle.assembler.specs.Instructions use
    ClearHighHalves, Double, EqualWide, Float, FloatOp, FloatToFloat, FloatToInt, FromXmm, IntToFloat, LoadWide, MulAdd, R15, Rax,
    Above, Adc, Add, Alu, And, Below, Bits, Bits16, Bits32, Bits64, Bits8, Cmp, Cqo, Div, Equal, Idiv, Imm, Imul, JumpIndirect, Lea, LeaWide, Less,
    LessOrEqual, Load, Lzcnt, Mem, Mov, Mul, Or, Parity, Pause, Popcnt, Rbp, Reg, Rorx, Rsp, Sar, Sbb, Set, Shift, ShiftImm, Shl, Shr, SignExtend,
    Store, Sub, Tzcnt, Ud2, Xor, ZeroExtend,
    SignsWide, Single, SpreadWide, StoreWide, TiesEven, ToXmm, TowardNegative, TowardPositive, TowardZero, Ucomis, Xmm1, Xmm2, Xmm3, Xmm7

abbrev at : List (ℕ × ℕ) → ℕ → ℕ
at [] i = 0
at (p ∷ rest) i = cond (eqb p.0 i) p.1 (at rest i)

abbrev flag : ℕ → Nzcv
flag f = record { n = eqb (f / 8) 1; z = eqb (f / 4 % 2) 1; c = eqb (f / 2 % 2) 1; o = eqb (f % 2) 1 }

abbrev bit : Bool → ℕ
bit b = cond b 1 0

abbrev run : List ℕ → Cpu Registers → Option (Cpu Registers)
run [] cpu = some cpu
run (word ∷ rest) cpu = elim (act word cpu) [ none ↦ none | some after ↦ run rest after ]

-- The memory is 256 bytes at `base`.
abbrev begin : (base : ℕ) → List ℕ → (x v : List (ℕ × ℕ)) → (wide f : ℕ) → Cpu Registers
begin base memory x v wide f = record { registers = record { x = at x; pc = 4096; v = at v; wide = wide; flags = flag f };
  bytes = λ a. get_or memory (a - base) 0 }

abbrev look : List ℕ → (ℕ → ℕ) → List ℕ
look [] f = []
look (i ∷ rest) f = f i ∷ look rest f

abbrev seen : (xs vs places : List ℕ) → Option (Cpu Registers) → List ℕ
seen xs vs places none = []
seen xs vs places (some cpu) =
    let f = cpu.registers.flags in
    look [ 0 ] (λ _. 8 * bit f.n + 4 * bit f.z + 2 * bit f.c + bit f.o) ++ look [ 0 ] (λ _. cpu.registers.pc)
      ++ look [ 0 ] (λ _. cpu.registers.wide) ++ look xs cpu.registers.x ++ look vs cpu.registers.v ++ look places cpu.bytes
"""


# What a run of these words has to unfold.
OPENED = {"clz": "RattleLemmas.Bits.count_leading_zeros", "ldp": "Rattle.assembler.specs.Machine.load", "stp": "Rattle.assembler.specs.Machine.stored",
          "ld": "Rattle.assembler.specs.Machine.load", "st": "Rattle.assembler.specs.Machine.stored",
          "rbit": "Rattle.assembler.specs.Integers.reversed", "cnt": "RattleLemmas.Bits.count_low_ones Rattle.assembler.specs.Integers.ones_by_byte",
          "addv": "Rattle.assembler.specs.Integers.byte_sum"}


def listed(values):
    return "[ " + ", ".join(map(str, values)) + " ]" if values else "[]"


def check(root, antt):
    run = subprocess.run([antt, "check", "--no-cache", "-j", "1", "src/specs/Hardware.antt"], cwd=root, text=True,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return run.returncode, run.stdout


def main(root, antt):
    all_cases = list(cases()) + list(wide_cases()) + list(integer_cases())
    work = root / "hardware"
    work.mkdir(exist_ok=True)
    (work / "cases.s").write_text(".text\n.arch armv8.5-a\n" + "\n".join(function(k, c[1]) for k, c in enumerate(all_cases)) + "\n")
    names = [f"case{k}" for k in range(len(all_cases))]
    (work / "run.c").write_text(C % ("\n".join(f"extern void {n}(struct state *);" for n in names), ", ".join(names)))
    subprocess.run(["clang", "-arch", "arm64", "-c", "cases.s"], cwd=work, check=True)
    subprocess.run(["clang", "-arch", "arm64", "-O1", "run.c", "cases.o", "-o", "run"], cwd=work, check=True)
    dump = subprocess.run(["objdump", "-d", "cases.o"], cwd=work, check=True, text=True, stdout=subprocess.PIPE).stdout
    words, inside = [], False
    for line in dump.splitlines():
        if re.search(r"<begin\d+>:", line):
            inside = True
            words.append([])
        elif re.search(r"<finish\d+>:", line):
            inside = False
        elif inside and (m := re.match(r"\s*[0-9a-f]+:\s+([0-9a-f]{8})\b", line)):
            words[-1].append(int(m[1], 16))
    if len(words) != len(all_cases) or any(len(w) != len(c[1]) for w, c in zip(words, all_cases)):
        raise SystemExit("objdump gave other lines")
    text = ""
    for k, (_, _, states, *_) in enumerate(all_cases):
        for s in states:
            items = [("x", i, 0, n) for i, n in s.get("x", {}).items()] + [("m", i, 0, n) for i, n in s.get("m", {}).items()]
            items += [("v", i, n >> 64, n % 2 ** 64) for i, n in s.get("v", {}).items()] + [("f", 0, 0, s.get("f", 0))]
            text += f"{k} {len(items)} " + " ".join(f"{a} {b} {c} {d}" for a, b, c, d in items) + "\n"
    out = subprocess.run([str(work / "run")], check=True, text=True, input=text, stdout=subprocess.PIPE).stdout.splitlines()
    fpcr, base = map(int, out[0].split())
    if fpcr:
        raise SystemExit(f"FPCR is {fpcr:#x} at the start")
    source, line, runs = ANTT, 1, 0
    source += f"\nabbrev memory : List ℕ\nmemory = {listed(MEMORY)}\n"
    for k, (form, lines, states, *answers) in enumerate(all_cases):
        source += f"\nwords{k} : words_of ({form}) ≡ {listed(words[k])}\nwords{k} = refl\n"
        opened = sorted({name for word, name in OPENED.items() if any(a.startswith(word) for a in lines)})
        unfolding = f"unfolding {' '.join(opened)}\n" if opened else ""
        for j, s in enumerate(states):
            got = out[line].split()
            line += 1
            for answer in answers:
                want = {27: s["x"].get(27, 0), **answer(s["x"])}
                if any(int(got[i]) != n for i, n in want.items()):
                    raise SystemExit(f"{form} gives another answer for {s}")
            if answers:
                continue
            x = [int(n) for n in got[:30]]
            v = [(int(got[30 + 2 * i]) << 64) + int(got[31 + 2 * i]) for i in range(32)]
            after = bytes.fromhex(got[95])
            touched = list(range(256)) if after != bytes(MEMORY) or "store" in s else []
            before_x = {**{i: n for i, n in s.get("x", {}).items()}, **{i: n + base for i, n in s.get("m", {}).items()}}
            before_v = dict(s.get("v", {}))
            wide = before_v.pop(30, 0) + (before_v.pop(31, 0) << 128)
            xs = [i for i in range(30) if i != 18]
            vs = list(range(30))
            pairs = lambda d: listed([f"({i}, {n})" for i, n in d.items()])
            seen = [int(got[94]), 4096 + 4 * len(lines), v[30] + (v[31] << 128)] + [x[i] for i in xs] + [v[i] for i in vs] + [after[i] for i in touched]
            source += (f"run{k}_{j} : seen {listed(xs)} {listed(vs)} {listed([base + i for i in touched])}\n"
                       f"    (run {listed(words[k])} (begin {base} memory {pairs(before_x)} {pairs(before_v)} {wide} {s.get('f', 0)}))\n"
                       f"    ≡ {listed(seen)}\n{unfolding}run{k}_{j} = refl\n")
            runs += 1
    (root / "src/specs/Hardware.antt").write_text(source)
    index = root / "src/specs.antt"
    if "pub mod Hardware" not in index.read_text():
        index.write_text(index.read_text() + "pub mod Hardware\n")
    code, output = check(root, antt)
    if code or " 0 rejected, 0 with holes" not in output:
        raise SystemExit(output[:4000])
    print(f"Accepted {len(all_cases)} forms from clang and {runs} runs on this Mac", flush=True)
