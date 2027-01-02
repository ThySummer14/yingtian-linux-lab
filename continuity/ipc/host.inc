// SPDX-License-Identifier: GPL-3.0-or-later
// Included inside the existing Lab to reuse its DisplayOut and source checks.
    split::Note first{}, previous{};
    unsigned fenced = 0;

    void receive_control() {
        split::ready(split::wire, 20000);
        host.one_control(split::wire);
    }
    void retained(const split::Note &n, bool present = true) {
        std::lock_guard<std::mutex> hold(host.lock_);
        CHECK(host.held_ahb_.count(n.sequence) == unsigned(present && askAhb));
        CHECK(host.held_.count(n.sequence) == unsigned(present && !askAhb));
        if (!present) return;
        AHardwareBuffer *buffer = nullptr;
        if (askAhb) buffer = host.held_ahb_.at(n.sequence).buffer;
        else CHECK(AImage_getHardwareBuffer(host.held_.at(n.sequence), &buffer) == AMEDIA_OK);
        CHECK(split::id(buffer) == n.allocation);
    }
    void release(const split::Note &n) {
        CHECK(n.kind == split::Release || n.kind == split::Replay);
        retained(n);
        receive_control();
        CHECK(host.lab_last.magic == kDisplayReleased && host.lab_last.a == n.sequence);
        retained(n, false);
        // Counted by the receiver only after validating the ancillary descriptor.
        if (n.kind == split::Release) ++fenced;
        CHECK(host.lab_fences == fenced);
        split::send_note(n);
    }
    void acknowledge_previous() {
        auto n = split::read_note();
        CHECK(n.kind == split::Release && n.step == previous.step &&
              n.sequence == previous.sequence && n.allocation == previous.allocation);
        release(n);
    }
    void expect_request(unsigned step) {
        auto n = split::read_note();
        if (n.kind == split::Pause) {
            CHECK(step == 3 && n.step == 2 && previous.step == 2 && n.sequence == previous.sequence &&
                  n.allocation == previous.allocation && fenced == 1);
            receive_control();
            bool hidden = false;
            CHECK(!host.wait_until_showing(std::chrono::milliseconds(0), &hidden) && hidden);
            retained(n);
            split::send_note(n);
            auto stale = split::read_note();
            CHECK(stale.kind == split::Stale && stale.step == 1 && stale.sequence != n.sequence &&
                  stale.sequence == first.sequence && stale.allocation == first.allocation);
            retained(stale, false);
            receive_control();
            CHECK(host.lab_last.magic == kDisplayReleased && host.lab_last.a == first.sequence &&
                  host.lab_last.b == 0 && host.lab_fences == fenced);
            hidden = false;
            CHECK(!host.wait_until_showing(std::chrono::milliseconds(0), &hidden) && hidden);
            retained(n);
            split::send_note(stale);
            auto resumed = split::read_note(160000);
            CHECK(resumed.kind == split::Resume && resumed.step == 2 && resumed.sequence == n.sequence &&
                  resumed.allocation == n.allocation);
            receive_control();
            CHECK(host.showing() && host.release_fences_);
            retained(resumed);
            split::send_note(resumed);
            n = split::read_note();
        }
        CHECK(n.kind == split::Next && n.step == step && !n.sequence && !n.allocation);
    }
    void verify(RvgGraphicsDevice *dev, unsigned step) {
        CHECK(step == previousStep + 1 && step <= 4);
        // A producer may emit another copy of the old frame before a present.
        // The app checks those pixels and retires the replay by its own sequence.
        split::Note frame{};
        for (unsigned i = 0; i < 12; ++i) {
            frame = split::read_note();
            CHECK(frame.step == step && frame.sequence && frame.allocation);
            if (previousStep) {
                CHECK(frame.sequence != previous.sequence && frame.allocation != previous.allocation);
                retained(previous);
            }
            if (frame.kind == split::Seen) break;
            CHECK(previousStep && frame.kind == split::Replay);
            release(frame);
        }
        CHECK(frame.kind == split::Seen);
        retained(frame);
        split::send_note(frame);
        if (previousStep) acknowledge_previous();
        if (step == 1) first = frame;
        previous = frame;
