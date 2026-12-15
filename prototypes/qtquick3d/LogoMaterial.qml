import QtQuick
import QtQuick3D
CustomMaterial {
    property TextureInput atlas: TextureInput { texture: Texture {} }
    property vector3d bodyColor: Qt.vector3d(1, 1, 1)
    property vector3d logo0: Qt.vector3d(1, 1, 1)      // P
    property vector3d logo1: Qt.vector3d(1, 1, 1)      // S left
    property vector3d logo2: Qt.vector3d(1, 1, 1)      // S right, inner
    property vector3d logo3: Qt.vector3d(1, 1, 1)      // S right, outer
    property real splitX: 0.00275
    property real texSRGB: 1
    property real ccAmt: 0.8
    property real ccRough: 0.05
    shadingMode: CustomMaterial.Shaded
    vertexShader: "shaders/logo.vert"
    fragmentShader: "shaders/logo.frag"
}
