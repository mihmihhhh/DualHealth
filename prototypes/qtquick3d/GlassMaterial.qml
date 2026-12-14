import QtQuick
import QtQuick3D
CustomMaterial {
    property vector3d capColor: Qt.vector3d(0.9, 0.9, 0.9)   // linear
    property real capAlpha: 0.1
    property real rough: 0.04
    property real ccRough: 0.02
    property real ccAmt: 1.0
    property real glassBoost: 1.25
    shadingMode: CustomMaterial.Shaded
    sourceBlend: CustomMaterial.One
    destinationBlend: CustomMaterial.OneMinusSrcAlpha
    depthDrawMode: Material.NeverDepthDraw
    fragmentShader: "shaders/glass.frag"
}
