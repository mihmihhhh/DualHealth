// clear caps (port of glass.js): the diffuse body keeps the cap's low opacity, specular + clearcoat reflections come through at
// full strength (premultiplied: rgb = body * a + specular, alpha rises a little under a highlight)
void MAIN() {
    BASE_COLOR = vec4(capColor, capAlpha);
    METALNESS = 0.0;
    ROUGHNESS = rough;
    SPECULAR_AMOUNT = 1.0;
    CLEARCOAT_AMOUNT = ccAmt;
    CLEARCOAT_ROUGHNESS = ccRough;
}
void POST_PROCESS() {
    vec3 spec = SPECULAR * glassBoost;
    vec3 body = max(COLOR_SUM.rgb - SPECULAR, vec3(0.0));
    float a = clamp(capAlpha + 0.6 * max(spec.r, max(spec.g, spec.b)), 0.0, 1.0);
    COLOR_SUM = vec4(body * capAlpha + spec, a);
}
