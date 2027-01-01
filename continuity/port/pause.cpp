// A simulated pause in submissions to the display, not a system suspend.
#include <cstdint>
#include <cstdio>
#include "DisplayPace.h"

int main()
{
    const unsigned rates[] = {60, 90, 120, 144};
    for (unsigned hz : rates) {
        const uint64_t period = (1000000U + hz / 2) / hz;
        const struct refreshes panel = {1000000, period, 50};
        struct display_pace pace = {};
        int64_t shown = 0;
        for (unsigned i = 0; i < 180; ++i) {
            const uint64_t at = panel.start + i * period + 500;
            shown = paceFrame(&pace, &panel, at, at + 2500, 2500, 1, 300, true);
        }
        const uint64_t handover = paceTime(&panel, shown) + 10000000;
        const uint64_t ready = handover + 2500;
        const int64_t next = paceFrame(&pace, &panel, handover, ready, 2500, 1, 300, true);
        const uint64_t first = paceTime(&panel, next);
        if (next <= shown || first < ready + 300 || first >= handover + 2 * period) {
            return 1;
        }
        printf("%u %llu\n", hz, (unsigned long long)(first - handover));
    }
    return 0;
}
