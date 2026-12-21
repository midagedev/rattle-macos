# Native scale leaf timings

Use trusted objects from [M6-scale](../M6-scale). The driver executes
machine code from both objects. It needs Apple Silicon, Python 3 and
the macOS command line tools. No compiler archive rebuild is needed
when the fixture is already available.

```sh
python3 -B M6-scale-runtime/run.py "$work" --pairs 32
```

The input directory contains `scale.rt`, `control.o` and `native.o`.
The harness checks the expected instruction change and overflow target
for each leaf before copying the original text words, including the
adapter, into one native executable. Relative addresses to the local
overflow trap remain unchanged. Each loop sets X27 to zero and makes
eight direct calls per iteration, reading X6 after each call. Arguments
to strict multiplication are limited to 24 bits. The halfword index
stays in 0–3.

* The chain feeds each result into the following argument or halfword
  index. Independent calls use the loop seed and call index instead.
* A C reference checks warmup checksums. Every measured pair must have
  matching old and new checksums. The timed intervals include the direct
  calls, input generation, accumulation and loop overhead. They exclude
  startup, compilation, warmup, checks and reporting.
* The driver rotates leaf order, alternates which version runs first
  and computes medians across leaves within each round, then across
  rounds. Changes use ratios within each pair, so the percentage need
  not equal the ratio of the two independently summarized durations.
  The interval reports the middle half of paired round changes.

## M3 Pro sample

Local archive14 and archive15 comparison with 32 pairs of 1,048,576 calls
per leaf per mode. Times are nanoseconds per call.

| Inputs | Group | Leaves | Old | New | Paired time change |
|---|---|---:|---:|---:|---:|
| Dependent | ×2, ×16, ×64 | 12 | 2.080 | 1.480 | −29.89% |
| Dependent | half | 1 | 3.260 | 2.551 | −21.28% |
| Dependent | ×15, ×17 controls | 8 | 2.079 | 2.080 | 0.00% |
| Independent | ×2, ×16, ×64 | 12 | 1.126 | 1.131 | 0.00% |
| Independent | half | 1 | 1.110 | 1.113 | 0.00% |
| Independent | ×15, ×17 controls | 8 | 1.129 | 1.124 | 0.00% |

An earlier 16-pair run gave −29.92% and −21.20% on the changed
dependent chains. These measure hot out-of-line leaves on a single
machine with normal scheduling. Inlining, surrounding work and data
dependencies will determine whether an application benefits.
