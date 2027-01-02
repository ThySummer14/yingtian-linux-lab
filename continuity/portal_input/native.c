// Bind only the three pinned MilinOS input senders to an in-process socketpair.
#include "context.inc"
typedef void JNIEnv;
typedef void *jclass;
typedef int64_t jlong;
typedef int32_t jint;
typedef float jfloat;
#define JNIEXPORT static
#define JNICALL
#define STATE(x) ((struct consumer_state *)(intptr_t)(x))
struct consumer_state {
    pthread_mutex_t input_lock;
    display_ctx *ctx;
};
#include "senders.inc"

// The sample array carries the six values produced by the Java fixture, without rounding to pixels.
void collect(struct InputEvent *events, int count, int id, int kind, int caps, int device,
             const float *sample, int flags, int buttons, int64_t time) {
    int pair[2];
    CHECK(socketpair(AF_UNIX, SOCK_STREAM, 0, pair) == 0);
    display_ctx sender = {.data_fd = pair[0]}, receiver = {.data_fd = pair[1]};
    struct consumer_state state = {.ctx = &sender};
    CHECK(pthread_mutex_init(&state.input_lock, NULL) == 0);
    jlong handle = (intptr_t)&state;
    if (count == 4) {
        Java_com_anland_consumer_Native_nativeSendTabletSample(NULL, NULL, handle, id, kind, caps, device,
                                                               sample[0], sample[1], sample[2], sample[3],
                                                               sample[4], sample[5], flags, buttons, time);
    } else if (kind < 0) {
        Java_com_anland_consumer_Native_nativeSendTouchFrame(NULL, NULL, handle);
    } else {
        Java_com_anland_consumer_Native_nativeSendTouch(NULL, NULL, handle, kind, sample[0], sample[1], id);
    }
    for (int i = 0; i < count; ++i)
        CHECK(poll_input_event(&receiver, &events[i], 100) == 1);
    CHECK(!input_header_pending(&receiver) && !receiver.fallback);
    CHECK(pthread_mutex_destroy(&state.input_lock) == 0);
    close(pair[0]);
    close(pair[1]);
}
