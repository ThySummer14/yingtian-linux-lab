/* Exchange two application messages on a private port. No service registration. */
#include <mach/mach.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include "Toy.h"

extern boolean_t Toy_server(mach_msg_header_t *, mach_msg_header_t *);
static mach_port_t endpoint;
static int replies;

kern_return_t Check_Sum(mach_port_t port, int32_t left, int32_t right, int32_t *total) {
    int64_t sum = (int64_t)left + right;
    if (port != endpoint || sum > INT32_MAX || sum < INT32_MIN)
        return KERN_INVALID_ARGUMENT;
    *total = (int32_t)sum;
    return KERN_SUCCESS;
}

static void *worker(void *unused) {
    (void)unused;
    while (replies < 2) {
        if (mach_msg_server_once(Toy_server, 4096, endpoint, 0) != MACH_MSG_SUCCESS)
            return NULL;
        ++replies;
    }
    return NULL;
}

int main(void) {
    pthread_t thread;
    int32_t total = 0;
    if (mach_port_allocate(mach_task_self(), MACH_PORT_RIGHT_RECEIVE, &endpoint) ||
        mach_port_insert_right(mach_task_self(), endpoint, endpoint, MACH_MSG_TYPE_MAKE_SEND) ||
        pthread_create(&thread, NULL, worker, NULL))
        return 1;
    if (Sum(endpoint, 3408, 2272, &total) != KERN_SUCCESS || total != 3408 + 2272)
        return 2;
    int32_t ignored = 0;
    if (Sum(endpoint, INT32_MAX, 1, &ignored) != KERN_INVALID_ARGUMENT ||
        pthread_join(thread, NULL) || replies != 2)
        return 3;
    if (mach_port_deallocate(mach_task_self(), endpoint) ||
        mach_port_mod_refs(mach_task_self(), endpoint, MACH_PORT_RIGHT_RECEIVE, -1))
        return 4;
    printf("private replies=%d sum=%d overflow=rejected\n", replies, total);
    return 0;
}
