// SPDX-License-Identifier: Apache-2.0
// Deterministic test of the Linux shim's handling of zero placeholders.
// Only the kernel reply is simulated. Run separately from real socket I/O.
#define _DARWIN_C_SOURCE 1
#include <assert.h>
#include <sys/socket.h>
#include <sys/uio.h>
#include <string.h>

static unsigned rights;
static int replies;
static ssize_t placeholder(int fd, struct msghdr *msg, int flags) {
    assert(fd == -1 && (flags & MSG_PEEK) && (flags & MSG_DONTWAIT));
    assert(msg->msg_iovlen == 1 && msg->msg_iov[0].iov_len == 1);
    assert(msg->msg_controllen >= CMSG_SPACE(rights * sizeof(int)));
    *(char *)msg->msg_iov[0].iov_base = 'm';
    msg->msg_controllen = CMSG_SPACE(rights * sizeof(int));
    memset(msg->msg_control, 0, msg->msg_controllen);
    struct cmsghdr *h = CMSG_FIRSTHDR(msg);
    assert(h);
    h->cmsg_level = SOL_SOCKET;
    h->cmsg_type = SCM_RIGHTS;
    h->cmsg_len = CMSG_LEN(rights * sizeof(int));
    msg->msg_flags = 0;
    replies++;
    return 1;
}

#define recvmsg(...) placeholder(__VA_ARGS__)
#include "../shim.c"
#undef recvmsg

int main(void) {
    // A leaked placeholder would expose, change the flags of, or close fd 0.
    assert(fcntl(0, F_SETFD, 0) == 0);
    const unsigned counts[] = {1, 64, 254};
    const unsigned rooms[] = {0, 19, 20, 24, 64};
    for (unsigned i = 0; i < sizeof counts / sizeof counts[0]; i++) {
        rights = counts[i];
        for (unsigned j = 0; j < sizeof rooms / sizeof rooms[0]; j++) {
            char data = 0;
            struct iovec iov = {&data, 1};
            unsigned char control[64], expected[64];
            memset(control, 0xaa, sizeof control);
            memcpy(expected, control, sizeof expected);
            struct lx_msghdr msg = {
                .iov = (uintptr_t)&iov, .iov_count = 1,
                .control = rooms[j] ? (uintptr_t)control : 0, .control_size = rooms[j]
            };
            assert(sys_recvmsg(-1, (long)&msg, 2 | 0x40 | 0x40000000, 0, 0, 0) == 1);
            assert(data == 'm' && msg.control_size == 0 && (msg.flags & 8));
            assert(memcmp(control, expected, sizeof control) == 0);
            assert(fcntl(0, F_GETFD) == 0);
        }
    }
    assert(replies == 15);
    puts("15 synthetic SCM_RIGHTS peek cases passed");
    return 0;
}
