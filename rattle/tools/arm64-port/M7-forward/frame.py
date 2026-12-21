# SPDX-License-Identifier: Apache-2.0
"""Conservative per-function X29 check for linked assembler sites."""

# Restrict the classifier to the encodings seen in this workload.
# Arithmetic, move, bitfield, ADRP and SIMD classes have at most a low
# Rd GPR destination. Reject even a SIMD Rd of 29 conservatively.
RD = {
    0x071, 0x0d4, 0x358, 0x480, 0x488, 0x489, 0x494, 0x495, 0x497, 0x49a,
    0x49b, 0x4d4, 0x4d6, 0x4d8, 0x4de, 0x4f3, 0x550, 0x558, 0x580, 0x588,
    0x58a, 0x592, 0x593, 0x5d0, 0x650, 0x680, 0x688, 0x689, 0x692, 0x694,
    0x695, 0x69a, 0x69b, 0x6d6, 0x750, 0x758, 0x759, 0x780, 0x788, 0x78a,
    0x792, 0x793, 0x795, 0x7d0,
}


def preserves(w):
    if w == 0xd503201f:  # NOP
        return True
    if w & 31 == 29:
        return False
    if w >> 21 in RD:
        return True
    # Strip size. Exclude pre/post indexing and all paired loads.
    mem = w & 0x3fffffff
    if mem & 0x3f800000 == 0x39000000:  # unsigned offset STR/LDR
        return True
    if mem & 0x3fa00c00 in (0x38000000, 0x38200800):  # unscaled, register offset
        return True
    if w & 0xffc00000 == 0xa9000000:  # STP offset
        return True
    atomic = w & 0xffe0fc00
    if atomic in (0xc8e0fc00, 0x88e0fc00):  # CASAL writes the expected register
        return (w >> 16) & 31 != 29
    return atomic in (0xf8e00000, 0xf8e08000, 0xc8c0fc00,
                      0x88c0fc00, 0xc880fc00, 0x8880fc00)


def walk(code, start, end, overflow):
    # Successful straight-line prologue establishes X29 before start+7.
    # The other arm at start+5 must transfer to the overflow handler.
    def target(i, shift, bits):
        sign = 1 << (bits-1)
        field = code[i] >> shift
        return i + (field & (sign-1)) - (field & sign)

    def jump(dest):
        if start <= dest < end and code[dest] in (0xa8c17bfd, 0xd65f03c0):
            raise ValueError("branch into epilogue after SP reset")
        pending.append(dest)

    if target(start+5, 0, 26) != overflow:
        raise ValueError("unexpected overflow target")
    pending = [start+7]
    seen = set()
    while pending:
        i = pending.pop()
        if i in seen:
            continue
        if not start+7 <= i < end:
            raise ValueError(f"edge out of active frame to {4*i:#x}")
        seen.add(i)
        w = code[i]
        if w == 0xa8c17bfd:  # LDP X29,X30,[SP],#16
            if (i <= start+7 or code[i-1] != 0x910003bf or i+1 >= end
                    or code[i+1] != 0xd65f03c0):
                raise ValueError("incomplete SP reset, X29 restore and RET")
            continue
        if w == 0:  # trap. RET is consumed only by the restore above.
            continue
        if w >> 26 == 5:
            dest = target(i, 0, 26)
            if dest != overflow:
                jump(dest)
            continue
        if w & 0xff000010 == 0x54000000:
            jump(target(i, 5, 19))
        elif w >> 26 == 37:
            # Calls returning to this caller must preserve X29.
            if start < target(i, 0, 26) < end:
                raise ValueError("BL into the current function body")
        elif not preserves(w):
            raise ValueError(f"unknown X29 effect {w:#x} at {4*i:#x}")
        pending.append(i+1)
    return seen


def check_walk():
    # A conditional branch chooses either the loop or the epilogue.
    sample = [0]*5 + [0x14000007, 0, 0x54000040, 0x17ffffff,
                      0x910003bf, 0xa8c17bfd, 0xd65f03c0]
    if walk(sample, 0, len(sample), 12) != {7, 8, 9, 10}:
        raise RuntimeError("unexpected loop closure")
    for index, word in [(7, 0xaa0003fd),   # MOV X29,X0
                        (7, 0x2a0003fd),   # MOV W29,W0
                        (7, 0xc8fdfc00),   # CASAL X29,...
                        (7, 0xf84087a0),   # LDR X0,[X29],#8
                        (7, 0x14000020),   # branch beyond frame
                        (8, 0x17fffffe),   # branch into prologue
                        (8, 0x97ffffff),   # call into body
                        (7, 0xd65f03c0),   # bare RET
                        (7, 0x14000003),   # jump to LDP
                        (7, 0x14000004),   # jump to RET
                        (9, 0xd503201f),   # missing SP reset
                        (11, 0xd503201f)]:  # fall through after restore
        bad = sample.copy()
        bad[index] = word
        try:
            walk(bad, 0, len(bad), 12)
        except ValueError:
            continue
        raise RuntimeError(f"missed bad frame step {word:#x}")
