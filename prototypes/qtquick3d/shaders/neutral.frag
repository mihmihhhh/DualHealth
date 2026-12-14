// Khronos PBR Neutral tone mapping (three.js NeutralToneMapping) + exposure, in linear HDR before the final sRGB encode
vec3 neutral(vec3 color) {
    const float startCompression = 0.8 - 0.04;
    const float desaturation = 0.15;
    float x = min(color.r, min(color.g, color.b));
    float offset = x < 0.08 ? x - 6.25 * x * x : 0.04;
    color -= offset;
    float peak = max(color.r, max(color.g, color.b));
    if (peak < startCompression) return color;
    float d = 1.0 - startCompression;
    float newPeak = 1.0 - d * d / (peak + d - startCompression);
    color *= newPeak / peak;
    float g = 1.0 - 1.0 / (desaturation * (peak - newPeak) + 1.0);
    return mix(color, vec3(newPeak) , g);
}
void MAIN() {
    vec4 c = texture(INPUT, INPUT_UV);
    vec3 rgb = c.a > 0.0001 ? c.rgb / c.a : vec3(0.0);   // un-premultiply: the transparent backdrop must stay untouched
    FRAGCOLOR = vec4(neutral(rgb * exposure) * c.a, c.a);
}
