import QtQuick
import QtQuick3D
CustomMaterial {
    property vector3d glowColor: Qt.vector3d(0.06, 0.18, 1.0)   // linear
    property real gain: 0.4
    property real uCorner: 0.562
    property TextureInput haloLut: TextureInput { texture: Texture {} }
    shadingMode: CustomMaterial.Shaded
    sourceBlend: CustomMaterial.One
    destinationBlend: CustomMaterial.One
    depthDrawMode: Material.NeverDepthDraw
    cullMode: Material.NoCulling
    fragmentShader: "shaders/halo.frag"
}
