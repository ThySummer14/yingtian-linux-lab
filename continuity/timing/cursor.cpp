// Synthetic Mac primary surface and cursor IDs. The quoted headers are checked upstream fragments.
// Only the first layer can be selected here. No actual IOSurface, synchronization or display.
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <utility>
#include <vector>

struct SwapLayer { bool ycbcr = false; };
struct Swap {
    uint32_t id = 0, surface = 0, requested = 0;
    std::vector<int> waits, signals;
    std::vector<SwapLayer> layers;
};
struct Composer {
#include "composes.inc"
};

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    uint64_t work_tickets_ = 0;
    const bool g_compositor_gpu_hint = true;
    for (char op : std::string(argv[1])) {
        uint32_t oscal[1]{};
#include "begin.inc"
        uint32_t ids[] = {oscal[0], 123, 124, 0, 0}, stamps[] = {0};
        constexpr unsigned delta = 0;
        std::vector<uint8_t> inband(0x150);
        uint32_t mask = op == 'D' ? 1 : op == 'M' ? 3 : 2;
        std::memcpy(inband.data() + 0x14c, &mask, sizeof mask);
        if (op == 'T') inband.resize(0x14c);
        const bool mac = op != 'P';
#include "layers.inc"
        if (op == 'W') swap.waits.push_back(1);
        if (op == 'S') swap.signals.push_back(1);
        bool cursor = false;
        auto update_cursor_layer = [&](auto &, unsigned, unsigned) { cursor = true; };
        auto swap_end = [&](Swap &&request) {
#include "ticket.inc"
            std::printf("%u %llu\n", request.id, static_cast<unsigned long long>(work_ticket));
        };
#include "end.inc"
        if (cursor != (op != 'D' && op != 'T' && op != 'P')) return 3;
    }
}
