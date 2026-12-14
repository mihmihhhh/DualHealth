// additive soft glow on the model's own <light>_glow shell (lights.js GLOW_MESH_FS): light colour x COLOR_0 x gain, a little
// less where the shell is seen edge-on; along the top edge the touchpad-side half is damped (it would lie on the pad's face).
// COLOR_0 is not readable from a CustomMaterial: its falloff is baked into haloLut (gen_halo.py), indexed by the shell's UV.
void MAIN() {
    BASE_COLOR = vec4(0.0);
    METALNESS = 0.0;
    ROUGHNESS = 1.0;
    SPECULAR_AMOUNT = 0.0;
}
void POST_PROCESS() {
    float u = UV0.x, v = UV0.y;
    float I = texture(haloLut, vec2((u - 0.39) / (1.05 - 0.39), v)).r;
    I *= mix(1.0, 0.15, (1.0 - smoothstep(uCorner - 0.1, uCorner, u)) * (1.0 - smoothstep(0.35, 0.6, v)));
    float facing = abs(dot(normalize(VAR_WORLD_NORMAL), normalize(CAMERA_POSITION - VAR_WORLD_POSITION)));
    vec3 c = glowColor * I * gain * mix(0.45, 1.0, smoothstep(0.05, 0.55, facing));
    COLOR_SUM = vec4(c, max(c.r, max(c.g, c.b)));
}
