// Run the unmodified panelSpan() on a centred 100 x 100 square.
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include "span.h"

int main(int argc, char **argv)
{
    if (argc != 5) {
        return 1;
    }
    const int w = std::atoi(argv[1]), h = std::atoi(argv[2]);
    const int panel_w = std::atoi(argv[3]), panel_h = std::atoi(argv[4]);
    if (w < 100 || h < 100 || panel_w <= 0 || panel_h <= 0) {
        return 1;
    }
    int32_t x0, x1, y0, y1;
    if (!panelSpan((w - 100) / 2, 100, w, panel_w, &x0, &x1) ||
        !panelSpan((h - 100) / 2, 100, h, panel_h, &y0, &y1)) {
        return 2;
    }
    std::printf("%d %d\n", x1 - x0, y1 - y0);
    return 0;
}
