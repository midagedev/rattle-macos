# SPDX-License-Identifier: Apache-2.0
"""Paired whole-process timings for the 17-crate assembler. Includes startup."""
from itertools import permutations
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter_ns


def compare(directory):
    modes = ("baseline", "old", "native")
    times = {mode: [] for mode in modes}
    expected = None
    # Balance all six orderings. The first pass only warms the file cache.
    for batch in range(5):
        for order in permutations(modes):
            for mode in order:
                start = perf_counter_ns()
                result = subprocess.run([directory/mode], capture_output=True, check=True, timeout=30)
                elapsed = (perf_counter_ns() - start) / 1e6
                output = result.stdout, result.stderr
                if expected is None:
                    expected = output
                if output != expected:
                    raise ValueError((mode, output))
                if batch:
                    times[mode].append(elapsed)
    for mode, values in times.items():
        print(mode, len(values), "median ms", round(median(values), 3))
    for control in ("baseline", "old"):
        ratios = [new/old for new, old in zip(times["native"], times[control])]
        print("native /", control, "median paired ratio", round(median(ratios), 3))


if __name__ == "__main__":
    compare(Path(sys.argv[1]).resolve())
