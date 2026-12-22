# SPDX-License-Identifier: Apache-2.0
"""Not a test: what each mode of isolated() costs, in waiting time and memory.

Run it with `python tests/measure.py`. copies=3 keeps up to three processes busy for a moment.
"""

import platform
import statistics
import subprocess
import time
import warnings

import support  # noqa: F401  (finds the package)

import rattle_native
from rattle_native import Isolation

SOURCE = """
#[unsafe(no_mangle)]
pub extern "C" fn small(a: u32) -> u32 { a ^ 1 }

/// Light work: one pass over the buffer.
#[unsafe(no_mangle)]
pub extern "C" fn pass(values: &mut [u8]) {
    let mut index = 0;
    while index < values.len() { values[index] ^= 1; index += 1; }
}

/// Heavy work on little data.
#[unsafe(no_mangle)]
pub extern "C" fn heavy(mut seed: u64, rounds: u64) -> u64 {
    let mut round = 0;
    while round < rounds {
        seed ^= seed << 13; seed ^= seed >> 7; seed ^= seed << 17;
        round += 1;
    }
    seed
}
"""
MODES = (
    ("direct", None),
    ("isolated", Isolation()),
    ("checksums", Isolation(checksums=True)),
    ("copies=2", Isolation(copies=2, repeatable=True)),
    ("copies=2, checksums", Isolation(copies=2, checksums=True, repeatable=True)),
    ("copies=3", Isolation(copies=3, repeatable=True)),
    ("copies=3, one wrong", Isolation(copies=3, repeatable=True)),
)


def timed(call, count):
    times = []
    for _ in range(count):
        start = time.perf_counter()
        call()
        times.append(time.perf_counter() - start)
    return statistics.median(times) * 1e6


def resident(module):
    """The workers' memory in MB, as ps gives it. Shared pages count in each."""
    pool = module._library.native
    pids = [str(w.process.pid) for w in getattr(pool, "workers", ()) if w]
    if not pids:
        return 0, 0.0
    out = subprocess.run(["ps", "-o", "rss=", "-p", ",".join(pids)], stdout=subprocess.PIPE)
    return len(pids), sum(map(int, out.stdout.split())) / 1024


def main():
    warnings.simplefilter("ignore", rattle_native.MismatchWarning)
    built = rattle_native.build(source=SOURCE, name="measure")
    print(f"Python {platform.python_version()}, macOS {platform.mac_ver()[0]}, median µs per call")
    print(f"{'':22}{'small':>10}{'1 MB pass':>12}{'heavy':>12}{'workers':>9}{'MB':>7}")
    for name, settings in MODES:
        module = rattle_native.isolated(built, settings) if settings else built.load()
        data = bytearray(1 << 20)
        module.small(1), module.pass_(data)
        if "wrong" in name:
            # The faulty worker is replaced each time, and that is most of the time here.
            module._library.native.faults[2] = "crash"
        few = 5 if "wrong" in name else 0
        times = (
            timed(lambda module=module: module.small(1), few or 2000),
            timed(lambda module=module, data=data: module.pass_(data), few or 100),
            timed(lambda module=module: module.heavy(1, 5_000_000), few or 11),
        )
        workers, memory = resident(module)
        print(f"{name:22}{times[0]:10.1f}{times[1]:12.0f}{times[2]:12.0f}{workers:9}{memory:7.0f}")
        if settings:
            module.__exit__()


if __name__ == "__main__":
    main()
