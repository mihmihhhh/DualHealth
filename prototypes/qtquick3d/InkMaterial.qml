import QtQuick
import QtQuick3D
CustomMaterial {
    property TextureInput atlas: TextureInput { texture: Texture {} }
    property vector3d bodyColor: Qt.vector3d(1, 1, 1)     // linear
    property vector3d inkColor: Qt.vector3d(1, 1, 1)      // linear
    property real inkOn: 0
    property real rough: 0.42
    property real specAmt: 0.3
    property real texSRGB: 1
    shadingMode: CustomMaterial.Shaded
    fragmentShader: "shaders/ink.frag"
}
