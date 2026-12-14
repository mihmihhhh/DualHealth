import QtQuick
import QtQuick3D
import QtQuick3D.AssetUtils

// Qt Quick 3D prototype of the Overview controller viewer. Model space after the load rotation: +Y = top edge of the
// controller on screen (the web "UPRIGHT" front view), +Z = toward the camera (the face), 1 unit = 1 cm.
Item {
    id: root
    // ---- set from Python
    property url modelUrl
    property url envUrl
    property var colourways: ({})
    property string colourway: "white"
    property bool shadowOn: true
    property real lightAz: -28           // degrees, 0 = from the camera, negative = from the left
    property real lightEl: 52
    property real lightIntensity: 1.0
    property int msaa: 4                 // 0 / 2 / 4 / 8
    property real probeExp: 1.7
    property real keyBright: 1.5
    property string tonemap: "linear"
    property real floorAlpha: 1.0
    property real floorBlend: 1
    property bool testCube: false
    property real floorW: 0.62
    property color floorColor: "#2e3037"
    property bool measuring: false
    signal loaded(real ms)
    signal info(string text)
    property bool loadDone: false
    property string infoText: ""

    // ---- camera state (target* = what the user asked for, the others ease toward it: damping/inertia)
    property real yaw: 0
    property real pitch: 0
    property real dist: 46
    property vector3d camTarget: Qt.vector3d(0, -1.5, 0)
    property real tYaw: 0
    property real tPitch: 0
    property real tDist: 46
    property string preset: "front"

    readonly property var presets: ({
        "front":      {yaw: 0,    pitch: 0,   dist: 46, fx: 0, fy: -1.5, fz: 0},
        "three_q":    {yaw: 35,   pitch: 48,  dist: 39, fx: 0, fy: -0.4, fz: -0.8},
        "right_grip": {yaw: 43.8, pitch: 23.2, dist: 23.6, fx: 5, fy: -2.2, fz: -0.6},
        "back":       {yaw: 180,  pitch: 0,   dist: 46, fx: 0, fy: 0,    fz: 0},
        "top":        {yaw: 0,    pitch: -72, dist: 32, fx: 0, fy: 0.2,  fz: 0},
        "left_grip":  {yaw: -52,  pitch: -14, dist: 24, fx: -5, fy: -0.6, fz: 0},
        "sticks":     {yaw: 0,    pitch: -12, dist: 14, fx: 0, fy: -1.2, fz: 0.4}
    })

    function setPreset(name, instant) {
        var p = presets[name]
        if (!p) return
        preset = name
        flyFrom = {yaw: yaw, pitch: pitch, dist: dist, fx: camTarget.x, fy: camTarget.y, fz: camTarget.z}
        var dy = p.yaw - yaw
        dy = ((dy + 540) % 360) - 180             // shortest way round
        flyTo = {yaw: yaw + dy, pitch: p.pitch, dist: p.dist, fx: p.fx, fy: p.fy, fz: p.fz}
        if (instant) {
            applyFly(1)
        } else {
            flyAnim.restart()
        }
    }
    property var flyFrom: ({})
    property var flyTo: ({})
    property real flyT: 0
    function applyFly(t) {
        var a = flyFrom, b = flyTo
        function m(k) { return a[k] + (b[k] - a[k]) * t }
        yaw = tYaw = m("yaw"); pitch = tPitch = m("pitch"); dist = tDist = m("dist")
        camTarget = Qt.vector3d(m("fx"), m("fy"), m("fz"))
    }
    onFlyTChanged: applyFly(flyT)
    NumberAnimation { id: flyAnim; target: root; property: "flyT"; from: 0; to: 1; duration: 600
                      easing.type: Easing.InOutCubic }

    // ---- damped orbit: runs only while the eased values are still moving (idle = zero frames requested)
    FrameAnimation {
        id: damp
        running: Math.abs(root.tYaw - root.yaw) > 0.01 || Math.abs(root.tPitch - root.pitch) > 0.01
                 || Math.abs(root.tDist - root.dist) > 0.01
        onTriggered: {
            var k = 1 - Math.pow(1 - 0.16, Math.min(frameTime, 0.05) * 60)   // same inertia at any frame rate
            root.yaw += (root.tYaw - root.yaw) * k
            root.pitch += (root.tPitch - root.pitch) * k
            root.dist += (root.tDist - root.dist) * k
        }
    }

    View3D {
        id: view
        anchors.fill: parent
        camera: cam
        renderMode: View3D.Offscreen
        environment: SceneEnvironment {
            backgroundMode: SceneEnvironment.Color
            clearColor: "#0b0c10"
            antialiasingMode: root.msaa > 0 ? SceneEnvironment.MSAA : SceneEnvironment.NoAA
            antialiasingQuality: root.msaa >= 8 ? SceneEnvironment.VeryHigh : root.msaa >= 4 ? SceneEnvironment.High : SceneEnvironment.Medium
            tonemapMode: root.tonemap === "linear" ? SceneEnvironment.TonemapModeLinear : root.tonemap === "aces" ? SceneEnvironment.TonemapModeAces : root.tonemap === "hejl" ? SceneEnvironment.TonemapModeHejlDawson : SceneEnvironment.TonemapModeFilmic
            lightProbe: Texture { source: root.envUrl }
            probeExposure: root.probeExp
            probeOrientation: Qt.vector3d(0, root.lightAz + 28, 0)   // the baked key panel sits at az -28
            skyboxBlurAmount: 0
        }

        Node {
            id: rig
            position: root.camTarget
            eulerRotation: Qt.vector3d(root.pitch, root.yaw, 0)
            PerspectiveCamera {
                id: cam
                z: root.dist
                fieldOfView: 30
                clipNear: 2
                clipFar: 110
            }
        }

        // key light: upper left, soft shadow onto the floor plane behind the controller
        DirectionalLight {
            id: key
            brightness: root.keyBright * root.lightIntensity
            color: "#fff4e6"
            castsShadow: root.shadowOn
            shadowMapQuality: Light.ShadowMapQualityHigh
            shadowFactor: 70
            property vector3d toLight: {
                var a = root.lightAz * Math.PI / 180, e = root.lightEl * Math.PI / 180
                return Qt.vector3d(Math.sin(a) * Math.cos(e), Math.sin(e), Math.cos(a) * Math.cos(e))
            }
            rotation: {
                // rotate -Z onto -toLight
                var b = Qt.vector3d(-toLight.x, -toLight.y, -toLight.z)
                var ax = Qt.vector3d(0 * b.z - (-1) * b.y, (-1) * b.x - 0 * b.z, 0)   // cross((0,0,-1), b)
                var w = 1 + (-1 * b.z)
                var l = Math.sqrt(w * w + ax.x * ax.x + ax.y * ax.y + ax.z * ax.z)
                return Qt.quaternion(w / l, ax.x / l, ax.y / l, ax.z / l)
            }
        }
        // cool rim from behind
        DirectionalLight {
            brightness: 0.35
            color: "#bcd0ff"
            eulerRotation: Qt.vector3d(-20, 160, 0)
        }

        // the floor: 4.7 cm behind the controller, a neutral soft pool that only catches the shadow
        Model {
            id: floor
            source: "#Rectangle"
            position: Qt.vector3d(0, 0, -4.7)
            scale: Qt.vector3d(root.floorW, root.floorW * 0.8, 1)
            castsShadows: false
            materials: PrincipledMaterial {
                baseColor: root.floorColor
                roughness: 1
                metalness: 0
                specularAmount: 0
                alphaMode: root.floorBlend ? PrincipledMaterial.Blend : PrincipledMaterial.Opaque
                opacity: root.floorAlpha
                baseColorMap: Texture { source: "pool.png" }
            }
        }

        Model { visible: root.testCube; source: "#Cube"; position: Qt.vector3d(15, 10, 0); scale: Qt.vector3d(0.1, 0.1, 0.1)
                materials: DefaultMaterial { diffuseColor: "red" } }
        Node {
            id: modelRoot
            scale: Qt.vector3d(100, 100, 100)             // glTF metres -> scene cm
            eulerRotation: Qt.vector3d(90, 0, 0)          // face +Y -> +Z, trigger edge (-Z) -> +Y
            RuntimeLoader {
                id: loader
                source: root.modelUrl
                onStatusChanged: {
                    if (status === RuntimeLoader.Error) root.info("RuntimeLoader error: " + errorString)
                    if (status === RuntimeLoader.Success) Qt.callLater(root.finishLoad)
                }
            }
        }
    }

    // ---------------------------------------------------------------------------------- colourways
    // group -> [node names, material names]; a mesh joins the first matching group (same table as colourway.js)
    readonly property var groups: ({
        shell_front: [["body_shell_white"], ["base_core_1011"]],
        shell_back: [["back_shell"], ["base_back_1002"]],
        core: [["body_core_black"], ["base_core_1011", "base_parts_1001"]],
        core_wells: [["body_core_black"], ["well_dark"]],
        touchpad: [["touchpad"], ["base_core_1011"]],
        sticks: [["stick_left", "stick_right"], ["base_parts_1001"]],
        triggers: [["trigger_l2", "trigger_r2"], ["base_parts_1001"]],
        bumpers: [["btn_l1", "btn_r1"], ["base_parts_1001"]],
        face_buttons: [["btn_circle", "btn_cross", "btn_square", "btn_triangle"], ["face_button_1011"]],
        face_caps: [["btn_circle", "btn_cross", "btn_square", "btn_triangle"], ["face_button_glass"]],
        dpad: [["dpad_up", "dpad_down", "dpad_left", "dpad_right"], ["dpad_1011"]],
        dpad_caps: [["dpad_up", "dpad_down", "dpad_left", "dpad_right"], ["dpad_glass"]],
        create_options: [["btn_create", "btn_options"], ["small_button_gloss_1011", "small_button_gloss_core"]],
        small_buttons: [["btn_ps"], ["small_button_gloss_1011", "small_button_gloss_core"]],
        mute_button: [["btn_mute"], ["base_core_1011", "base_parts_1001"]]
    })
    property var slots: []        // {model, index, group, matName}
    property var cloneSrc: ({})

    function walk(n, ancestors, out) {
        if (!n) return
        var names = ancestors.slice()
        if (n.objectName) names.push(n.objectName)
        if (n.materials !== undefined) out.push({node: n, anc: names})
        if (n.children) for (var i = 0; i < n.children.length; i++) walk(n.children[i], names, out)
    }

    function finishLoad() {
        
        var inst = loader
        indexModel(inst)
        applyColourway(colourway)
        loadDone = true
        loaded(Date.now())
    }

    function indexModel(inst) {
        var models = []
        walk(inst, [], models)
        var slotList = [], dump = []
        for (var i = 0; i < models.length; i++) {
            var m = models[i].node, anc = models[i].anc
            for (var j = 0; j < m.materials.length; j++) {
                var mat = m.materials[j]
                var matName = mat.objectName
                var grp = ""
                for (var g in groups) {
                    var spec = groups[g]
                    var nodeOk = false
                    for (var a = 0; a < anc.length && !nodeOk; a++) nodeOk = spec[0].indexOf(anc[a]) >= 0
                    if (nodeOk && spec[1].indexOf(matName) >= 0) { grp = g; break }
                }
                if (matName === "lightbar_left" || matName === "lightbar_right") {
                    // the importer drops KHR_materials_emissive_strength (strength 3 on the shipped lightbar): restore it (x1.25 like lights.js)
                    mat.emissiveFactor = Qt.vector3d(0.075, 0.225, 1.25)
                }
                slotList.push({model: m, index: j, group: grp, matName: matName, orig: mat})
                dump.push(anc[anc.length - 1] + ":" + matName + "->" + grp)
            }
        }
        slots = slotList
        infoText = "models=" + models.length + " slots=" + slotList.length + " :: " + dump.join(" | ")
        info(infoText)
    }

    function cloneMaterial(src) {
        var props = ["baseColor", "baseColorMap", "metalness", "roughness", "metalnessMap", "roughnessMap",
                     "metalnessChannel", "roughnessChannel", "normalMap", "normalStrength", "occlusionMap",
                     "occlusionAmount", "emissiveMap", "emissiveFactor", "clearcoatAmount", "clearcoatRoughnessAmount",
                     "clearcoatNormalStrength", "specularAmount", "specularTint", "opacity", "alphaMode",
                     "alphaCutoff", "cullMode", "indexOfRefraction", "lighting", "opacityMap"]
        var c = Qt.createQmlObject('import QtQuick3D; PrincipledMaterial {}', root, "clone")
        for (var i = 0; i < props.length; i++) {
            try { if (src[props[i]] !== undefined) c[props[i]] = src[props[i]] } catch (e) {}
        }
        c.objectName = src.objectName
        return c
    }

    property var ownMats: ({})
    function applyColourway(name) {
        colourway = name
        var cw = colourways[name]
        if (!cw || slots.length === 0) return
        for (var i = 0; i < slots.length; i++) {
            var s = slots[i]
            if (!s.group) continue
            var spec = cw.groups[s.group]
            var key = s.group + "|" + s.matName
            var mat = ownMats[key]
            if (!mat) {
                mat = cloneMaterial(s.orig)
                ownMats[key] = mat
                var arr = []
                for (var k = 0; k < s.model.materials.length; k++) arr.push(s.model.materials[k])
                // (re)assign this slot's material; other slots keep theirs
                arr[s.index] = mat
                s.model.materials = arr
            } else if (s.model.materials[s.index] !== mat) {
                var arr2 = []
                for (var k2 = 0; k2 < s.model.materials.length; k2++) arr2.push(s.model.materials[k2])
                arr2[s.index] = mat
                s.model.materials = arr2
            }
            if (!spec) continue
            if (spec.color) mat.baseColor = spec.color
            if (spec.texture === "none") mat.baseColorMap = null
            else if (spec.texture === "model" && !mat.baseColorMap) mat.baseColorMap = s.orig.baseColorMap
            if (spec.roughness !== null && spec.roughness !== undefined) mat.roughness = Math.min(1, spec.roughness)
            if (spec.metalness !== null && spec.metalness !== undefined) mat.metalness = spec.metalness
            if (spec.clearcoat !== null && spec.clearcoat !== undefined) mat.clearcoatAmount = spec.clearcoat
            if (spec.clearcoat_roughness !== null && spec.clearcoat_roughness !== undefined)
                mat.clearcoatRoughnessAmount = spec.clearcoat_roughness
        }
    }

    // ---------------------------------------------------------------------------------- input
    MouseArea {
        id: mouse
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton
        property real lx: 0
        property real ly: 0
        property bool lightDrag: false
        onPressed: (e) => {
            lx = e.x; ly = e.y
            lightDrag = (e.modifiers & Qt.AltModifier) !== 0
            flyAnim.stop()
        }
        onPositionChanged: (e) => {
            var dx = e.x - lx, dy = e.y - ly
            lx = e.x; ly = e.y
            if (lightDrag) {
                root.lightAz = ((root.lightAz + dx * 0.4 + 540) % 360) - 180
                root.lightEl = Math.max(5, Math.min(90, root.lightEl - dy * 0.3))
            } else {
                root.tYaw -= dx * 0.4
                root.tPitch = Math.max(-89, Math.min(89, root.tPitch - dy * 0.4))
            }
        }
        onWheel: (w) => {
            root.tDist = Math.max(8, Math.min(60, root.tDist * Math.pow(0.999, w.angleDelta.y)))
        }
        onDoubleClicked: root.setPreset("front")
    }
}
