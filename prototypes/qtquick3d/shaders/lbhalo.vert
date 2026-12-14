// lift the patch 0.04 mm (glTF metres) off the surface it re-draws (the master polygonOffset -1 / -4): the depth test then always passes on
// the surface itself and never on anything in front of it (no glow through the shell)
void MAIN() {
    VERTEX += NORMAL * 0.00004;
}
