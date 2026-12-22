# SPDX-License-Identifier: Apache-2.0
"""Guess what holds at the head of each loop. AnTT decides if it does.

Run the machine code and the MIR side by side on a few arguments. A register
or stack slot that is still read and equals a local on every arrival is a seat."""
import random

ALL = (1 << 64) - 1
ORDER = {"Eq": lambda a, b: a == b, "Ne": lambda a, b: a != b, "Lt": lambda a, b: a < b,
         "Le": lambda a, b: a <= b, "Gt": lambda a, b: a > b, "Ge": lambda a, b: a >= b}
MATH = {"BitAnd": lambda a, b: a & b, "BitOr": lambda a, b: a | b, "BitXor": lambda a, b: a ^ b,
        "Add": lambda a, b: a + b, "Sub": lambda a, b: a - b, "Mul": lambda a, b: a * b,
        "Move": lambda a, b: a, "Cast": lambda a, b: a, "Neg": lambda a, b: -a, "Shr": lambda a, b: a >> b}
class Stop(Exception):
    pass


BITS = {"flag": 1, "byte": 8, "half": 16, "long": 32, "quad": 64, "size": 64,
        "i8": 8, "i16": 16, "i32": 32, "i64": 64, "isize": 64}
# The bits of a register that hold a value.
ROOM = {**BITS, "flag": 8}


def number(sort, v):
    """The number that a register's low bits stand for."""
    v &= (1 << ROOM[sort]) - 1
    return v - (1 << BITS[sort]) if sort[0] == "i" and v >> BITS[sort] - 1 else v


def seen_as(sort, v):
    """The register once those bits are extended."""
    return number(sort, v) & ALL


def quotient(a, b):
    """Rounds toward zero."""
    if b == 0:
        raise Stop("division by zero")
    return abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)


class File(dict):
    """Registers and slots that log what is read and written."""

    def __init__(self):
        super().__init__({i: 0xDEAD0000 + i for i in range(200)})
        self.log = []

    def __getitem__(self, r):
        self.log.append(("read", r))
        return super().__getitem__(r)

    def __setitem__(self, r, v):
        self.log.append(("write", r))
        super().__setitem__(r, v)


def backward(words):
    """Targets of backward branches: the heads, in address order."""
    heads = set()
    for i, w in enumerate(words):
        if w >> 26 == 5:
            field, bits = w & 0x3FFFFFF, 26
        elif w >> 25 & 63 == 0x1A or w >> 24 == 0x54:
            field, bits = w >> 5 & 0x7FFFF, 19
        else:
            continue
        if field >> (bits - 1):
            heads.add(i + field - (1 << bits))
    return sorted(heads)


def logical(w):
    """DecodeBitMasks for a logical immediate."""
    n, r, s = w >> 22 & 1, w >> 16 & 63, w >> 10 & 63
    size = 64 if n else 1 << ((s ^ 63).bit_length() - 1)
    s, r = s % size, r % size
    ones = (1 << s + 1) - 1
    turned = (ones >> r | ones << size - r) & (1 << size) - 1
    return sum(turned << i for i in range(0, 64, size))


def machine(words, args, heads, limit):
    """Arrivals of the machine code, as (label, registers and slots, those it still reads)."""
    x = File()
    x.update(enumerate(args))
    x[31] = 0
    pc, compared, seen = 0, (0, 0, 64), []
    for _ in range(limit):
        if pc in heads:
            x.log.append(("head", len(seen)))
            seen.append((heads.index(pc), dict(x.items()), set()))
        w = words[pc]
        wide = w >> 31
        mask = ALL if wide else ALL >> 32
        d, n, m, top = w & 31, w >> 5 & 31, w >> 16 & 31, w >> 24 & 127
        pc += 1
        a = lambda: x[n] & mask
        b = lambda: x[m] & mask
        go = lambda bits, field: pc - 1 + (field - (1 << bits) if field >> bits - 1 else field)
        if w == 0x910003BF:
            result, live = x[6], set()
            for what, r in reversed(x.log):
                if what == "head":
                    seen[r][2].update(live)
                else:
                    (live.add if what == "read" else live.discard)(r)
            return seen, result
        if w == 0xD503201F:
            continue
        if w >> 26 == 5:
            pc = go(26, w & 0x3FFFFFF)
            continue
        if top in (0x34, 0x35):
            if ((x[d] & mask) != 0) == (top == 0x35):
                pc = go(19, w >> 5 & 0x7FFFF)
            continue
        near = lambda v: v - (1 << compared[2]) if v >> compared[2] - 1 else v
        signed = lambda f: lambda p, q, _: f(near(p), near(q))
        plain = lambda f: lambda p, q, _: f(p, q)
        conditions = {10: signed(ORDER["Ge"]), 11: signed(ORDER["Lt"]), 12: signed(ORDER["Gt"]),
                      13: signed(ORDER["Le"]), 0: plain(ORDER["Eq"]), 1: plain(ORDER["Ne"]), 2: plain(ORDER["Ge"]),
                      3: plain(ORDER["Lt"]), 8: plain(ORDER["Gt"]), 9: plain(ORDER["Le"])}
        if w >> 24 == 0x54:
            if conditions[w & 15](*compared):
                pc = go(19, w >> 5 & 0x7FFFF)
            continue
        if w >> 21 in (0x7C0, 0x7C2) and n == 29:
            slot = 63 + (512 - (w >> 12 & 511)) // 8
            if w >> 21 == 0x7C0:
                x[slot] = x[d]
            else:
                x[d] = x[slot]
            continue
        if w >> 22 in (0x2A4, 0x2A5) and n == 29:
            slot, second = 63 + 128 - (w >> 15 & 127), w >> 10 & 31
            if w >> 22 == 0x2A4:
                x[slot], x[slot - 1] = x[d], x[second]
            else:
                x[d], x[second] = x[slot], x[slot - 1]
            continue
        sets = top in (0x2B, 0x6B, 0x31, 0x71, 0x6A) or w >> 23 & 255 == 0xE4
        if top in (0x6B, 0x71):
            compared = a(), w >> 10 & 4095 if top == 0x71 else b(), 64 if wide else 32
            if d == 31:
                continue
        if top == 0x31 and d == 31 and w >> 10 & 4095:
            compared = a(), -(w >> 10 & 4095) & mask, 64 if wide else 32
            continue
        if sets:
            top &= 0x1F if top in (0x6A, 0x72) else 0x5F
        amount = w >> 10 & 63
        if top in (0x0B, 0x4B, 0x0A, 0x2A, 0x4A):
            p, q = a(), b() << amount & mask
            if w >> 21 & 1:
                q ^= mask
            r = {0x0B: p + q, 0x4B: p - q, 0x0A: p & q, 0x2A: p | q, 0x4A: p ^ q}[top]
        elif top in (0x11, 0x51):
            r = (w >> 10 & 4095) << (12 if w >> 22 & 1 else 0)
            r = a() + r if top == 0x11 else a() - r
        elif top in (0x12, 0x32, 0x52) and not w >> 23 & 1:
            v = logical(w) & mask
            p = a()
            r = {0x12: p & v, 0x32: p | v, 0x52: p ^ v}[top]
        elif top in (0x12, 0x52, 0x72):
            shift, v = 16 * (w >> 21 & 3), w >> 5 & 0xFFFF
            r = ~(v << shift) if top == 0x12 else v << shift if top == 0x52 else \
                x[d] & ~(0xFFFF << shift) | v << shift
        elif top == 0x1B and not w >> 21 & 7:
            extra, product = x[w >> 10 & 31] & mask if w >> 10 & 31 != 31 else 0, a() * b()
            r = extra - product if w >> 15 & 1 else extra + product
        elif w >> 21 & 0x3FF == 0xD6 and w >> 10 & 63 in (2, 3, 8, 9, 10):
            p, q, bits = a(), b(), 64 if wide else 32
            s, t = (number(f"i{bits}", v) for v in (p, q))
            r = {2: p // q if q else 0, 3: quotient(s, t) if t else 0, 8: p << q % bits, 9: p >> q % bits,
                 10: s >> q % bits}[w >> 10 & 63]
        elif top == 0x13 and w >> 22 & 1 == wide:
            low, high, bits = w >> 16 & 63, w >> 10 & 63, 64 if wide else 32
            if low and high != bits - 1:
                raise Stop(f"word {w:#x}")
            v = a() & (1 << high + 1) - 1
            r = (v - (1 << high + 1) if v >> high else v) >> low
        elif w >> 10 == 0x2CD007:
            r = x[d] & ~255 | a() & 255
        elif top == 0x53:
            low, high = w >> 16 & 63, w >> 10 & 63
            r = a() >> low & (1 << high - low + 1) - 1 if high >= low else \
                (a() & (1 << high + 1) - 1) << (64 if wide else 32) - low
        elif top == 0x1A and w >> 5 & 0x7F == 0x3F:
            r = int(conditions[w >> 12 & 15 ^ 1](*compared))
        else:
            raise Stop(f"word {w:#x}")
        if sets and top not in (0x4B, 0x51):
            compared = r & mask, 0, 64 if wide else 32
        if d != 31:
            x[d] = r & mask
    raise Stop("too many steps")


def source(f, args, limit):
    """The same for the MIR."""
    x = dict(enumerate(args))
    seen, count = [], [0]

    def read(a):
        kind, v = a[0][1:-1].split()
        return x[int(v)] if kind == "local" else int(v)

    def run(code):
        for s in code:
            count[0] += 1
            if count[0] > limit:
                raise Stop("too many steps")
            if s[0] == "step":
                name, own, d, given = s[1:]
                to = own[-1] if name in ("Cast", "TruncatingCast") else own[0]
                a = number(own[0], read(given[0]))
                b = number(own[1] if name in ("Shl", "Shr") else own[0], read(given[-1]))
                bits = BITS[to]
                if name in ORDER:
                    r, to = int(ORDER[name](a, b)), "flag"
                elif name in ("Shl", "Shr") and not 0 <= b < bits:
                    raise Stop("shift")
                elif name == "Shl":
                    r = number(to, a << b)
                elif name == "Not":
                    r = number(to, a ^ (1 << bits) - 1) if to != "flag" else 1 - a
                elif name == "TruncatingCast":
                    r = number(to, a)
                elif name in ("Div", "Rem"):
                    r = quotient(a, b)
                    if number(to, r) != r:
                        raise Stop("overflow")
                    r = r if name == "Div" else a - r * b
                else:
                    r = MATH[name](a, b)
                if number(to, r) != r or to == "flag" and r not in (0, 1):
                    raise Stop("overflow")
                x[d] = r & ALL
            elif s[0] == "ret":
                return "ret", read(s[1])
            elif s[0] == "exit":
                return "exit", s[1]
            else:
                end = None
                if s[0] == "branch":
                    end = run(s[2] if x[s[1]] else s[3])
                elif s[0] == "block":
                    end = run(s[1])
                    if end and end[0] == "exit":
                        end = ("exit", end[1] - 1) if end[1] else None
                elif s[0] == "loop":
                    while True:
                        seen.append((s[1], dict(x)))
                        end = run(s[2])
                        if end and end[0] == "ret":
                            break
                        if end and end[1]:
                            end = "exit", end[1] - 1
                            break
                if end:
                    return end
        return None

    end = run(f["code"])
    return seen, end[1]


def guess(f, words, low, tries=60, limit=20000):
    """Stops, and for each head its seats and what the locals hold. `low`
    covers each narrow local, not only where the rest of the register is junk."""
    stops = backward(words)
    labels = f["loops"]
    if len(stops) != labels:
        raise ValueError(f"{len(stops)} heads in the code and {labels} loops in the MIR")
    rng, visits, reads = random.Random(5), [[] for _ in stops], [set() for _ in stops]
    for _ in range(tries):
        args = [rng.getrandbits(rng.choice([2, 3, 5, 6])) % (1 << BITS[s]) for s in f["takes"]]
        args = [-a & ALL if s[0] == "i" and rng.random() < .4 else a for a, s in zip(args, f["takes"])]
        high = [a & (1 << ROOM[s]) - 1 | rng.getrandbits(64) & ~((1 << ROOM[s]) - 1) for a, s in zip(args, f["takes"])]
        try:
            left, r = source(f, args, limit)
            right, q = machine(words, high, stops, limit)
        except (Stop, KeyError):
            continue
        if [l for l, _ in left] != [l for l, _, _ in right] or r != seen_as(f["back"], q):
            raise ValueError("the machine code and the MIR arrive differently")
        for (label, mir), (_, regs, live) in zip(left, right):
            visits[label].append((mir, regs))
            reads[label] |= live
    heads = []
    for label, met in enumerate(visits):
        if not met:
            raise ValueError(f"loop {label} was never reached")
        seats, holds = [], []
        for local in f["heads"][label]:
            for r in sorted(reads[label] - {31}):
                if any(mir[local] != seen_as(f["kinds"][local] or "quad", regs[r]) for mir, regs in met):
                    continue
                junk = low or any(mir[local] != regs[r] for mir, regs in met)
                term = f["kinds"][local] if junk else "quad"
                if r not in seats:
                    seats.append(r)
                holds.append((local, term, seats.index(r)))
                break
        heads.append((seats, holds))
    return stops, heads
