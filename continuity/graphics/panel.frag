#version 450
layout(location = 0) out vec4 result;

void main() {
    uvec2 pixel = uvec2(gl_FragCoord.xy);
    uint red = (pixel.x / 31u) & 1u;
    uint green = (pixel.y / 17u) & 1u;
    result = vec4(float(red), float(green), float(red ^ green), 1.0);
}
