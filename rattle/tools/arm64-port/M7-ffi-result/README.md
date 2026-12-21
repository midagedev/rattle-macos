# M7.6 · Darwin read and write results and Linux errno words

Run `ANTT=/absolute/path/to/antt python3 -B check.py` here on Apple Silicon
with Xcode Command Line Tools installed.

The [shim contract](../../../compiler/backend/runtime/darwin/shim.h)
reserves signed results from −4095 through −1 for Linux errors.
The model of [answer and fail](../../../compiler/backend/runtime/darwin/shim.c)
proves that nonnegative signed longs survive unchanged regardless of stale
errno. For negative input and a translated errno in 1 through 4095, the
64-bit result belongs to the reserved interval and decoding recovers that
errno. A separate theorem specializes this to a libSystem read returning −1.

The C probe compiles the actual shim and observes every errno number
from 1 through the SDK's ELAST. It supplies both the translated number
and the returned word to generated AnTT equalities. It also exercises
the public syscall dispatcher with a bad descriptor, an empty nonblocking
pipe, one byte of data and EOF. Negative proofs check stale errno on
success, a lost minus sign, an off-by-one error threshold and errno zero.

The proof assumes the signed 64-bit representation and a correctly set
errno on failure. The probe checks selected numeric translations independently.
It does not formally derive the C implementation or establish the intended
Linux mapping for every Darwin error. Other handlers may use different
policies, including close on EINTR.

## One write through the dispatcher

The native probe calls Linux syscall number 1 through the actual Darwin
shim. It checks EBADF, zero length, a one-byte success and a short write
to a nonblocking pipe. A 2 MiB request exceeds the pipe capacity on the
tested system. The next one-byte request must return Linux EAGAIN. The
probe closes the writer and checks every byte against the requested prefix.
The observed count and error word become AnTT equalities. The capacity
is measured at runtime and the test assumes the first short write fills
the pipe.

`write_count` proves that a successful count and the caller's pending
suffix sum to the request, including zero and partial results. The caller
retains the entire request after a reported error in `write_error`.
Two mutations ignore partial progress or consume the request on failure.
This accounting assumes that a successful count matches the transferred
prefix and an error reports no progress. It does not model retries,
signals, concurrent writers or durability.
