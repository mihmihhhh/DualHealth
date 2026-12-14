// PS logo, per-piece colours (ink.js logo mode). The GLB's btn_ps core mesh is base + P + S-left + S-right, four separate UV islands
// (base v ~0.34-0.56, S-right u < 0.3, P and S-left share u ~0.7 but are told apart by object-space x); the Qt importer cannot
// carry the master's per-vertex part id, so the pieces are classified from UV + local position.
VARYING vec3 vLocal;
void MAIN() {
    vec2 uv = UV0;
    bool isBase = uv.y > 0.25 && uv.y < 0.7 && uv.x > 0.6;
    vec3 tex = texSRGB > 0.5 ? pow(texture(atlas, UV0).rgb, vec3(2.2)) : texture(atlas, UV0).rgb;
    vec3 col = bodyColor * tex;
    if (!isBase) {
        if (uv.x < 0.3) col = vLocal.x < splitX ? logo2 : logo3;
        else if (vLocal.x < -0.00137) col = logo1;
        else col = logo0;
    }
    BASE_COLOR = vec4(col, 1.0);
    METALNESS = 0.0;
    ROUGHNESS = 0.1;
    SPECULAR_AMOUNT = 0.5;
    CLEARCOAT_AMOUNT = ccAmt;
    CLEARCOAT_ROUGHNESS = ccRough;
}
