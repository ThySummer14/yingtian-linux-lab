// An original, unfiltered 1:1 sample. The render pipeline blends premultiplied BGRA.
#include <metal_stdlib>
using namespace metal;

vertex float4 cover(uint id [[vertex_id]]) {
    float x = id == 1 ? 3.0f : -1.0f;
    float y = id == 2 ? 3.0f : -1.0f;
    return float4(x, y, 0.0f, 1.0f);
}

fragment float4 overlay(float4 at [[position]], texture2d<float, access::read> layer [[texture(0)]]) {
    return layer.read(uint2(at.xy));
}
