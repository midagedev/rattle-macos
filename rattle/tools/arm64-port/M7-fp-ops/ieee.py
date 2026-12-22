# SPDX-License-Identifier: Apache-2.0
"""Integer oracle for selected binary32 and binary64 operations. FPCR uses
rounding mode 0 nearest-even, 1 up, 2 down, 3 to zero. 4 is FRINTA only."""
from math import isqrt
from random import Random

IOC, OFC, UFC, IXC = 1, 4, 8, 16


def increment(negative, mode, low, remainder, unit):
    if not remainder:
        return False
    if mode in (0, 4):
        return 2*remainder > unit or (2*remainder == unit and (mode == 4 or low % 2))
    return mode == (2 if negative else 1)


class Format:
    def __init__(self, size):
        self.f = 52 if size else 23
        self.bias = 1023 if size else 127
        self.sign = 1 << (63 if size else 31)
        self.one = self.bias << self.f
        self.inf = (2*self.bias + 1) << self.f
        self.quiet = 1 << (self.f - 1)
        self.min_shift = 1 - self.bias - self.f

    def split(self, bits):
        """Finite magnitude as an integer times a power of two."""
        exp, frac = divmod(bits % self.sign, 1 << self.f)
        if exp:
            return (1 << self.f) + frac, exp - self.bias - self.f
        return frac, self.min_shift

    def pack(self, sign, val, power, mode):
        if not val:
            return sign, 0
        required = val.bit_length() - 1 - self.f + power
        shift = max(self.min_shift, required)
        unit = 1 << max(0, shift-power)
        low, rem = divmod(val << max(0, power-shift), unit)
        low += increment(sign, mode, low, rem, unit)
        # Hidden bit contributes the first biased exponent unit.
        bits = ((shift-self.min_shift) << self.f) + low
        if bits >= self.inf:
            infinity = mode == 0 or mode == (2 if sign else 1)
            return sign + self.inf - (not infinity), OFC | IXC
        status = IXC if rem else 0
        if required < self.min_shift and rem:
            status |= UFC
        return sign | bits, status

    def unary(self, op, x, mode):
        a = x % self.sign
        sign = x - a
        if op < 3:
            return (x, a, x ^ self.sign)[op], 0
        out = Format(op == 5) if op in (4, 5) else self
        sign = out.sign if sign else 0
        if a > self.inf:
            payload = ((a-self.inf) << out.f) >> self.f
            return sign | out.inf | out.quiet | payload, 0 if a & self.quiet else IOC
        if op == 3 and sign and a:
            return self.inf | self.quiet, IOC
        if a == self.inf:
            return sign | out.inf, 0
        if not a:
            return sign, 0
        val, power = self.split(a)
        if op in (4, 5):
            return out.pack(sign, val, power, mode)
        if op == 3:
            # Scale to the final significand. Compare the exact square
            # against the square of its midpoint before rounding.
            shift = (val.bit_length()-1+power)//2 - self.f
            square = val << (power - 2*shift)
            low = isqrt(square)
            rem = square - low*low
            if rem and (mode == 1 or (mode == 0 and 4*square > (2*low+1)**2)):
                low += 1
            return self.pack(0, low, shift, mode)[0], IXC if rem else 0
        unit = 1 << max(0, -power)
        low, rem = divmod(val << max(0, power), unit)
        low += increment(sign, op-8 if op <= 12 else mode, low, rem, unit)
        return self.pack(sign, low, 0, mode)[0], IXC if op == 14 and rem else 0

    def fused(self, op, x, y, a, mode):
        if op in (1, 2):
            x ^= self.sign
        if op in (2, 3):
            a ^= self.sign
        # Cases have at most one NaN and no simultaneous 0*inf and NaN.
        for v in (a, x, y):
            if v % self.sign > self.inf:
                return v | self.quiet, 0 if v & self.quiet else IOC
        ps = (x ^ y) & self.sign
        ads = a & self.sign
        if self.inf in (x % self.sign, y % self.sign):
            if 0 in (x % self.sign, y % self.sign) or (a % self.sign == self.inf and ps != ads):
                return self.inf | self.quiet, IOC
            return ps | self.inf, 0
        if a % self.sign == self.inf:
            return a, 0
        n, np = self.split(x)
        m, mp = self.split(y)
        z, zp = self.split(a)
        power = min(np+mp, zp)
        product = n*m << (np+mp-power)
        addend = z << (zp-power)
        value = (-product if ps else product) + (-addend if ads else addend)
        if not value:
            return (ps if ps == ads else self.sign if mode == 2 else 0), 0
        return self.pack(self.sign if value < 0 else 0, abs(value), power, mode)

    def samples(self):
        q, one, inf = self.quiet, self.one, self.inf
        for x in (0, 1, 2*q-1, 2*q, one-2*q, one-1, one, one+1, one+q,
                  one+2*q, one+2*q+q//2, inf-1, inf, inf+1, inf+q+23):
            yield x
            yield x | self.sign
        if self.f == 52:
            # Halfway cases in binary64 to binary32 conversion.
            for x in (one + (1<<28), one + (3<<28), (self.bias-150) << 52):
                yield x
                yield x | self.sign

        rng = Random(123456)
        for _ in range(512):
            yield rng.randrange(2*self.sign)

    def triples(self):
        one, sign, inf = self.one, self.sign, self.inf
        # Exact product (1+ulp)(1-ulp) = 1-ulp². Rounding it before
        # cancellation loses the small nonzero residue.
        for x, y, a in [(one+1, one-2, one), (inf-1, one+1, inf-1),
                        (inf, 0, one), (inf, one, inf), (one, one, inf),
                        (1, one-2*self.quiet, 0), (0, one, 0),
                        (inf+3, one, one), (one, inf+self.quiet+5, one),
                        (one, one, inf+7)]:
            for i in range(8):
                yield x ^ (sign if i&1 else 0), y ^ (sign if i&2 else 0), a ^ (sign if i&4 else 0)

        rng = Random(654321)
        for _ in range(512):
            yield tuple(rng.randrange(self.inf) + rng.randrange(2)*self.sign for _ in range(3))
