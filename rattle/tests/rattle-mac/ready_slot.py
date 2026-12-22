#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""ready_slot.py PROGRAM: checks how each function tests that its table is ready.

A generic function reads its table's ready slot, and calls the runtime's first routine if it is 0. Another
thread may have filled the table, so ARM64 may satisfy the later loads of the other slots before that
load unless it is an acquire (ldar or ldapr), or a barrier follows it (dmb ish or ishld). A run can't
show this, so the test reads the instructions.
"""

import re
import subprocess
import sys

START = "_table_0"
LINE = re.compile(r"^([0-9a-f]{16})\t(\S+)(?:\t(.*))?$")


def instructions(program):
    text = subprocess.run(["otool", "-tv", program], check=True, capture_output=True, text=True).stdout
    found = [LINE.match(line) for line in text.splitlines()]
    return [(int(m[1], 16), m[2], (m[3] or "").split(";")[0].strip()) for m in found if m]


def start_address(program):
    names = subprocess.run(["nm", program], check=True, capture_output=True, text=True).stdout
    found = [line.split() for line in names.splitlines()]
    return next((int(it[0], 16) for it in found if len(it) == 3 and it[2] == START), None)


def fault(code, call):
    """Says what is wrong with the test before the call at this index, or gives None."""
    after = code[call][0] + 4
    for branch in range(call - 1, max(call - 12, 1), -1):
        if code[branch][1] == "b.ne" and int(code[branch][2], 16) == after:
            break
    else:
        return "no branch around the call"
    tested = re.fullmatch(r"(x\d+), #0x0", code[branch - 1][2])
    if code[branch - 1][1] != "cmp" or not tested:
        return "no comparison with 0"
    at, is_ordered = branch - 2, False
    if code[at][1] == "dmb" and code[at][2] in ("ish", "ishld"):
        at, is_ordered = at - 1, True
    _, name, operands = code[at]
    if name not in ("ldr", "ldur", "ldar", "ldapr") or operands.split(",")[0] != tested[1]:
        return "no load of the tested register: %s %s" % (name, operands)
    if name in ("ldar", "ldapr") or is_ordered:
        return None
    return "a plain load: %s %s" % (name, operands)


def main():
    program = sys.argv[1]
    code, start = instructions(program), start_address(program)
    calls = [
        i for i, (_, name, operands) in enumerate(code)
        if name == "bl" and start is not None and operands in (START, hex(start))
    ]
    faults = [(code[i][0], fault(code, i)) for i in calls]
    for address, message in faults:
        if message:
            print("FAIL: before the call at %#x: %s" % (address, message))
    if not calls:
        print("FAIL: no function starts its table")
    if not calls or any(message for _, message in faults):
        return 1
    print("PASS: %d ready slots are read in order" % len(calls))
    return 0


sys.exit(main())
