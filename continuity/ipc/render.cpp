// SPDX-License-Identifier: GPL-3.0-or-later
// Renderer and app both load this library in their own processes. The app
// never launches the synthetic client and only receives completed frames.
#define FLOW_UNIT 6
#include "wire.hpp"
#include <thread>
#include "gpud.h"
#include "launcher.inc"

namespace flow {
int setup = -1, channel = -1;
bool direct = false, copy = false;
unsigned width = 0, height = 0;
#include "worker.inc"
} // namespace flow

namespace split {
int wire = -1, reports = -1;
std::thread worker;

void close_pair() {
    FLOW_REQUIRE(!close(wire) && !close(reports));
    wire = reports = -1;
}

static void init(int fd, int sync, int w, int h) {
    FLOW_REQUIRE(wire < 0 && reports < 0 && !flow::width && !flow::height);
    FLOW_REQUIRE((w == 320 && h == 192) || (w == 3408 && h == 2272) || (w == 2272 && h == 3408));
    FLOW_REQUIRE(fd >= 0 && sync >= 0 && fd != sync);
    for (int socket : {fd, sync}) {
        int type = 0;
        socklen_t n = sizeof type;
        FLOW_REQUIRE(!getsockopt(socket, SOL_SOCKET, SO_TYPE, &type, &n) && type == SOCK_SEQPACKET);
        // Bound all protocol reads even if a peer stops halfway through a handle.
        timeval timeout{25, 0};
        for (int option : {SO_RCVTIMEO, SO_SNDTIMEO})
            FLOW_REQUIRE(!setsockopt(socket, SOL_SOCKET, option, &timeout, sizeof timeout));
    }
    wire = fd;
    reports = sync;
    flow::width = w;
    flow::height = h;
}
} // namespace split

#define PRODUCER(name) Java_lab_yingtian_ipc_Producer_##name
extern "C" JNIEXPORT jboolean JNICALL PRODUCER(startRender)(JNIEnv *, jclass, jint wire, jint reports,
                                                           jboolean direct, jint w, jint h) {
    split::init(wire, reports, w, h);
    flow::direct = direct;
    split::worker = std::thread(flow::run);
    return true;
}

extern "C" JNIEXPORT jboolean JNICALL PRODUCER(finishRender)(JNIEnv *, jclass) {
    FLOW_REQUIRE(split::worker.joinable());
    split::worker.join();
    split::close_pair();
    return true;
}

extern "C" JNIEXPORT jboolean JNICALL PRODUCER(startDisplay)(JNIEnv *, jclass, jint wire, jint reports,
                                                            jint w, jint h) {
    split::init(wire, reports, w, h);
    return true;
}
