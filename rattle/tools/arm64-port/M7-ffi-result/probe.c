// SPDX-License-Identifier: Apache-2.0
// Include the actual translation unit so we exercise static answer and fail.
#include "../../../compiler/backend/runtime/darwin/shim.c"
#include <assert.h>

_Static_assert(sizeof(long) == 8, "Darwin ARM64 long");

int main(void) {
    for (int e = 1; e <= ELAST; ++e) {
        int translated = rattle_linux_errno(e);
        assert(translated > 0 && translated <= 4095);
        errno = e;
        long result = answer(-1);
        assert(result == -(long)translated);
        assert(answer(LONG_MIN) == result);
        assert(answer(LONG_MAX) == LONG_MAX);
        assert(answer(0) == 0);
        printf("%d %d %lu\n", e, translated, (unsigned long)result);
    }
    assert(rattle_linux_errno(EAGAIN) == 11);
    assert(rattle_linux_errno(ENOSYS) == 38);
    assert(rattle_linux_errno(INT_MAX) == 5);

    char c = 0;
    int fds[2];
    assert(pipe(fds) == 0);
    assert(fcntl(fds[0], F_SETFL, O_NONBLOCK) == 0);
    assert(rattle_linux_call(-1, (long)&c, 1, 0, 0, 0, 0) == -9);
    assert(rattle_linux_call(fds[0], (long)&c, 1, 0, 0, 0, 0) == -11);
    assert(write(fds[1], "x", 1) == 1);
    errno = EIO;
    assert(rattle_linux_call(fds[0], (long)&c, 1, 0, 0, 0, 0) == 1 && c == 'x');
    assert(close(fds[1]) == 0);
    assert(rattle_linux_call(fds[0], (long)&c, 1, 0, 0, 0, 0) == 0);
    assert(close(fds[0]) == 0);
    return 0;
}
