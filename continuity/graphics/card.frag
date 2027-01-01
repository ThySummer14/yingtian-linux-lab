#version 450
// Half-transparent premultiplied red card. Transparent corners still
// participate in the blend, exposing replacement of destination alpha.
layout(location = 0) out vec4 result;

void main() {
    ivec2 p = ivec2(gl_FragCoord.xy) - ivec2(1600,1072);
    ivec2 d = max(abs(p * 2 - 127) - 80, ivec2(0));
    float a = d.x*d.x + d.y*d.y <= 32*32 ? 128.0/255.0 : 0.0;
    result = vec4(a, 0.0, 0.0, a);
}
