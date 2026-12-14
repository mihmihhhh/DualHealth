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
vec3 enc(vec3 x) { x = clamp(x, 0.0, 1.0); return mix(x * 12.92, 1.055 * pow(x, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, x)); }
vec3 dec(vec3 x) { return mix(x / 12.92, pow((x + 0.055) / 1.055, vec3(2.4)), step(0.04045, x)); }
void MAIN() {
    vec4 c = texture(INPUT, INPUT_UV);
    // the lightbar halo (lbhalo.frag) adds its intensity S to the alpha channel (1 + S on an opaque pixel); the master adds the halo
    // AFTER tone mapping in display space (min(1, display + srgb(colour x S))): same here, so it blooms softly onto white shells too
    float S = max(c.a - 1.0, 0.0);
    float a = min(c.a, 1.0);
    vec3 rgb = a > 0.0001 ? c.rgb / a : vec3(0.0);   // un-premultiply: the transparent backdrop must stay untouched
    vec3 lin = neutral(rgb * exposure);
    if (S > 0.0) lin = dec(min(vec3(1.0), enc(lin) + enc(haloColor * S)));
    FRAGCOLOR = vec4(lin * a, a);
}
