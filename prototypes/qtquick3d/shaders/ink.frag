// symbol ink (port of ink.js): body = material colour, printed symbol = ink; the symbol mask comes from the atlas texel's luminance
void MAIN() {
    vec4 t = texture(atlas, UV0);
    vec3 texLin = texSRGB > 0.5 ? pow(t.rgb, vec3(2.2)) : t.rgb;
    float L = dot(texLin, vec3(0.2126, 0.7152, 0.0722));
    vec3 stock = bodyColor * texLin;                                  // the stock "colour x texel" path (inkOn = 0)
    vec3 painted = mix(bodyColor, inkColor, 1.0 - smoothstep(0.3, 0.6, L));
    BASE_COLOR = vec4(mix(stock, painted, inkOn), 1.0);
    METALNESS = 0.0;
    ROUGHNESS = rough;
    SPECULAR_AMOUNT = specAmt;
}
