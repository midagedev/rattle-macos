# SPDX-License-Identifier: Apache-2.0
"""Build the crate in bounds/ and call it. With --verify, the prover checks its contracts first."""

import sys
from pathlib import Path

import rattle_native


def main(verify=False):
    path = Path(__file__).with_name("bounds")
    bounds = rattle_native.build(path, deps=["core"], verify=verify).load()
    # The proof assumes `low <= high`. Nothing checks that at run time, so the caller does.
    low, high = 10, 20
    assert low <= high
    print([bounds.clamp(value, low, high) for value in (5, 15, 25)])
    try:
        bounds.clamp(-1, low, high)
    except OverflowError as error:
        print(error)


if __name__ == "__main__":
    main("--verify" in sys.argv[1:])
