# M7.6 · Darwin read results and Linux errno words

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
