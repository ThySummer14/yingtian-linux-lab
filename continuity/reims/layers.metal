// SPDX-License-Identifier: GPL-3.0-or-later
// Original offscreen inputs. No UI assets or system shaders.
#include <metal_stdlib>
using namespace metal;

vertex float4 cover(uint vid [[vertex_id]]) {
    return float4(vid == 1 ? 3.f : -1.f, vid == 2 ? 3.f : -1.f, 0, 1);
}

fragment float4 card(float4 pos [[position]]) {
    int2 p = int2(pos.xy) % int2(167, 103);
    int2 corner = max(abs(2*p - int2(161, 97)) - int2(90, 42), 0);
    float a = dot(float2(corner),float2(corner)) <= 400.f ? 128.f/255.f : 0.f;
    return float4(a,0,0,a);
}

fragment float4 snapshot(float4 pos [[position]], texture2d<float, access::read> layer [[texture(0)]]) {
    return layer.read(uint2(pos.xy));
}

fragment float4 fetch(float4 previous [[color(0)]]) {
    return previous * (127.f/255.f) + float4(0,128.f/255.f,0,128.f/255.f);
}
