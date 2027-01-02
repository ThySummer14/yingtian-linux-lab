// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <cstdint>
namespace composition_test {
constexpr uint32_t blue = 0xff0000ff, green = 0xff00ff00;
// CPU reference, independent of the shader's 2*p and distance expression.
static uint32_t reference(unsigned x, unsigned y, uint32_t background, bool fetched) {
    const int a = x % 167, b = y % 103;
    int dx = a < 36 ? 71 - 2 * a : a > 125 ? 2 * a - 251 : 0;
    int dy = b < 28 ? 55 - 2 * b : b > 69 ? 2 * b - 139 : 0;
    auto color = background;
    if (dx * dx + dy * dy <= 400)
        color = background == blue ? 0xff80007f : background == green ? 0xff807f00 : 0x80800000;
    if (fetched && x >= 12 && x < 111 && y >= 16 && y < 83)
        return color == 0xff80007f ? 0xff40803f : 0xff00807f;
    return color;
}

inline uint32_t step_color(unsigned step, unsigned x, unsigned y) {
    return reference(x, y, step == 3 ? green : blue, step == 2);
}
constexpr unsigned panelSelector = 252;
constexpr unsigned surfaceId = 42;
} // namespace composition_test
