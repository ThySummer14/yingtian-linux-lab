// SPDX-License-Identifier: GPL-3.0-or-later
// Independent input for the tablet fork's mode8_vulkan.rs test, authored for this lab.
// Stream 1 supplies the first float4 at stride 48. Stream 2 is a zero translation.
#include <metal_stdlib>
using namespace metal;

struct Input {
    float4 point [[attribute(0)]];
};
struct Projected {
    float4 point [[position]];
};
vertex Projected cover(Input p [[stage_in]], constant float4 &shift [[buffer(2)]]) {
    return {p.point + shift};
}
fragment float4 pixel() {
    return float4(1.0f, 0.0f, 0.0f, 1.0f);
}
