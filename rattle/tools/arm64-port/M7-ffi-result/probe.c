// SPDX-License-Identifier: Apache-2.0
// Include the actual translation unit so we exercise static answer and fail.
#include "../../../compiler/backend/runtime/darwin/shim.c"
#include <assert.h>

_Static_assert(sizeof(long) == 8, "Darwin ARM64 long");

static void probe_write(void) {
    static unsigned char data[2 * 1024 * 1024];
    for (size_t i = 0; i < sizeof data; ++i) data[i] = (unsigned char)(i % 251);
    int fds[2];
    assert(pipe(fds) == 0);
    assert(fcntl(fds[1], F_SETFL, O_NONBLOCK) == 0);
    assert(rattle_linux_call(-1, (long)data, 1, 0, 0, 0, 1) == -9);
    errno = EIO;
    assert(rattle_linux_call(fds[1], (long)data, 0, 0, 0, 0, 1) == 0);
    errno = EIO;
    long sent = rattle_linux_call(fds[1], (long)data, sizeof data, 0, 0, 0, 1);
    assert(sent > 0 && sent < (long)sizeof data);
    long full = rattle_linux_call(fds[1], (long)data, 1, 0, 0, 0, 1);
    assert(full == -11);
    assert(close(fds[1]) == 0);
    unsigned char buf[4096];
    long seen = 0;
    for (;;) {
        ssize_t n = read(fds[0], buf, sizeof buf);
        assert(n >= 0 && seen + n <= sent);
        if (!n) break;
        assert(memcmp(buf, data + seen, n) == 0);
        seen += n;
    }
    assert(seen == sent);
    assert(close(fds[0]) == 0);
    printf("write %zu %ld %ld %lu\n", sizeof data, sent, seen, (unsigned long)full);
}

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
    assert(rattle_linux_call(fds[1], (long)"x", 1, 0, 0, 0, 1) == 1);
    errno = EIO;
    assert(rattle_linux_call(fds[0], (long)&c, 1, 0, 0, 0, 0) == 1 && c == 'x');
    assert(close(fds[1]) == 0);
    assert(rattle_linux_call(fds[0], (long)&c, 1, 0, 0, 0, 0) == 0);
    assert(close(fds[0]) == 0);
    probe_write();
    return 0;
}
