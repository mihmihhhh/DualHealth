import QtQuick
import QtQuick3D
import QtQuick3D.AssetUtils
import QtQuick3D.Helpers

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
    property real lightAz: -134          // studio.js convention: 0 = from the player's side (screen down), -134 = upper left; elevation from the face plane
    property real lightEl: 52
    property real exposure: 1.05         // renderer.toneMappingExposure (dark theme)
    property string tonemap: "neutral"   // neutral (Khronos PBR Neutral, custom Effect) | linear | bloom (ExtendedSceneEnvironment glow + linear)
    property bool glowOn: true           // additive halo shells (lightbar glow meshes)
    property real haloGain: 1.6
    property real lbStrength: 1.25       // LIGHT_STRENGTH.lightbar
    property vector3d lbColor: Qt.vector3d(0.0, 0.0, 1.0)     // linear, peak channel 1: the app's default lightbar [0,0,255] (state.py DEFAULT_LIGHTBAR), not the GLB's blue (0.06, 0.18, 1)
    property real bloomStrength: 0.9
    property real bloomThreshold: 1.0
    property real glassBoost: 2.0
    property real metalRoughMul: 0.45   // roughness scale on the metallic-coat shells (Qt rough-metal lobe vs three.js: tuning)
    property real ccBoost: 0.0           // round 2: NO clearcoat on the metallic-coat shells (the spec's 0.6 coat read as a glossy lacquer over paint, with white bevel streaks; the master reads as a satin metal). Audited exception
    property real metalComp: 3.0         // multi-scatter energy compensation gain on metallic coats (0 = off)
    property real metalCcRough: 0.0      // >0: clearcoat roughness on metallic shells (broad sheen, no mirror streak)
    property real metalRoughFixed: 0.32 // >0: coloured/neutral metal shells use this roughness and no roughness map (satin lobe)
    property real metalCompNeutral: 0.4  // share of metalComp kept on NEUTRAL metals (sterling silver reads too bright with the full comp)
    property real metalFill: 0.1         // small tinted emissive on NEUTRAL metals only (x (1 - saturation)); coloured metals get none
    property real lightIntensity: 1.0
    property int msaa: 4                 // 0 / 2 / 4 / 8
    property real probeExp: 1.0
    property real keyBright: 0.5
    property real rimBright: 0.8
    property real floorAlpha: 1.0
    property real floorBlend: 1
    property bool testCube: false
    property real floorW: 0.62
    property color floorColor: "#333436"
    property bool measuring: false
    signal loaded(real ms)
    signal info(string text)
    property bool loadDone: false
    property string infoText: ""

    // ---- camera state (target* = what the user asked for, the others ease toward it: damping/inertia)
    property real yaw: 0
    property real pitch: 0
    property real dist: 48
    property vector3d camTarget: Qt.vector3d(0, -1.5, 0)
    property real tYaw: 0
    property real tPitch: 0
    property real tDist: 48
    property string preset: "front"

    readonly property var presets: ({
        "front":      {yaw: 0,    pitch: 0,   dist: 48, fx: 0, fy: -1.5, fz: 0},
        "three_q":    {yaw: 35,   pitch: 48,  dist: 39, fx: 0, fy: -0.4, fz: -0.8},
        "right_grip": {yaw: 43.8, pitch: 23.2, dist: 35.0, fx: 5, fy: -2.2, fz: -0.6},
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
    property bool useLook: false
    function syncRig() { if (!useLook) rig.eulerRotation = Qt.vector3d(pitch, yaw, 0) }
    onYawChanged: syncRig()
    onPitchChanged: syncRig()
    function setCam(y, p, d, fx, fy, fz) {
        useLook = false
        yaw = tYaw = y; pitch = tPitch = p; dist = tDist = d
        camTarget = Qt.vector3d(fx, fy, fz)
        syncRig()
    }
    // exact pose with an arbitrary up vector (the master's `camera` command: pos/target/up in the viewer frame, cm)
    function setLook(px, py, pz, tx, ty, tz, ux, uy, uz) {
        var zx = px - tx, zy = py - ty, zz = pz - tz
        var d = Math.sqrt(zx * zx + zy * zy + zz * zz); zx /= d; zy /= d; zz /= d
        var xx = uy * zz - uz * zy, xy = uz * zx - ux * zz, xz = ux * zy - uy * zx
        var n = Math.sqrt(xx * xx + xy * xy + xz * xz); xx /= n; xy /= n; xz /= n
        var yx = zy * xz - zz * xy, yy = zz * xx - zx * xz, yz = zx * xy - zy * xx
        var tr = xx + yy + zz, qw, qx, qy, qz
        if (tr > 0) { var S = Math.sqrt(tr + 1) * 2; qw = S / 4; qx = (yz - zy) / S; qy = (zx - xz) / S; qz = (xy - yx) / S }
        else if (xx > yy && xx > zz) { S = Math.sqrt(1 + xx - yy - zz) * 2; qw = (yz - zy) / S; qx = S / 4; qy = (yx + xy) / S; qz = (zx + xz) / S }
        else if (yy > zz) { S = Math.sqrt(1 + yy - xx - zz) * 2; qw = (zx - xz) / S; qx = (yx + xy) / S; qy = S / 4; qz = (zy + yz) / S }
        else { S = Math.sqrt(1 + zz - xx - yy) * 2; qw = (xy - yx) / S; qx = (zx + xz) / S; qy = (zy + yz) / S; qz = S / 4 }
        useLook = true
        dist = tDist = d
        camTarget = Qt.vector3d(tx, ty, tz)
        rig.rotation = Qt.quaternion(qw, qx, qy, qz)
    }
    property var flyFrom: ({})
    property var flyTo: ({})
    property real flyT: 0
    function applyFly(t) {
        if (useLook) { useLook = false }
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

    Rectangle { anchors.fill: parent; color: "#0b0c10" }   // the page's dark stage (the web canvas is transparent over it: Neutral must not tone the backdrop)
    View3D {
        id: view
        anchors.fill: parent
        camera: cam
        renderMode: View3D.Offscreen
        environment: root.tonemap === "bloom" ? envBloom : envPlain
        Texture { id: probeTex; source: root.envUrl }
        SceneEnvironment {
            id: envPlain
            backgroundMode: SceneEnvironment.Transparent
            antialiasingMode: root.msaa > 0 ? SceneEnvironment.MSAA : SceneEnvironment.NoAA
            antialiasingQuality: root.msaa >= 8 ? SceneEnvironment.VeryHigh : root.msaa >= 4 ? SceneEnvironment.High : SceneEnvironment.Medium
            tonemapMode: SceneEnvironment.TonemapModeLinear
            lightProbe: probeTex
            probeExposure: root.probeExp
            probeOrientation: Qt.vector3d(0, 0, root.lightAz + 134)   // the baked room has its key panel at the Studio preset's azimuth
            effects: root.tonemap === "neutral" ? [neutralFx] : []
        }
        ExtendedSceneEnvironment {
            id: envBloom
            backgroundMode: SceneEnvironment.Transparent
            antialiasingMode: root.msaa > 0 ? SceneEnvironment.MSAA : SceneEnvironment.NoAA
            antialiasingQuality: SceneEnvironment.High
            tonemapMode: SceneEnvironment.TonemapModeLinear
            exposure: root.exposure
            lightProbe: probeTex
            probeExposure: root.probeExp
            probeOrientation: Qt.vector3d(0, 0, root.lightAz + 134)
            glowEnabled: true
            glowStrength: root.bloomStrength
            glowIntensity: 0.8
            glowBloom: 0.2
            glowHDRMinimumValue: root.bloomThreshold
            glowHDRMaximumValue: 8
            glowHDRScale: 2
            glowBlendMode: ExtendedSceneEnvironment.GlowBlendMode.Additive
            glowLevel: ExtendedSceneEnvironment.GlowLevel.One | ExtendedSceneEnvironment.GlowLevel.Two | ExtendedSceneEnvironment.GlowLevel.Three
        }
        Effect {
            id: neutralFx
            property real exposure: root.exposure
            property vector3d haloColor: root.lbColor
            passes: Pass { shaders: Shader { stage: Shader.Fragment; shader: "shaders/neutral.frag" } }
        }

        Node {
            id: rig
            position: root.camTarget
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
            brightness: root.keyBright * root.lightIntensity * root.keyOn
            color: "#fffcf8"
            castsShadow: root.shadowOn
            shadowMapQuality: Light.ShadowMapQualityHigh
            shadowFactor: 70
            property vector3d toLight: {
                // studio.js lightDir (master frame x, y = face normal, z = player side) -> viewer frame (x, -z, y)
                var a = root.lightAz * Math.PI / 180, e = root.lightEl * Math.PI / 180
                return Qt.vector3d(Math.sin(a) * Math.cos(e), -Math.cos(a) * Math.cos(e), Math.sin(e))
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
        // cool rim from behind, opposite the reflected room's key (studio.js _lights)
        DirectionalLight {
            brightness: root.rimBright * root.keyOn
            color: "#dde6f6"
            property vector3d toLight: {
                var a = (root.lightAz + 162 + 180) * Math.PI / 180, e = 22 * Math.PI / 180
                return Qt.vector3d(Math.sin(a) * Math.cos(e), -Math.cos(a) * Math.cos(e), Math.sin(e))
            }
            rotation: {
                var b = Qt.vector3d(-toLight.x, -toLight.y, -toLight.z)
                var ax = Qt.vector3d(b.y, -b.x, 0)
                var w = 1 - b.z
                var l = Math.sqrt(w * w + ax.x * ax.x + ax.y * ax.y + ax.z * ax.z)
                return Qt.quaternion(w / l, ax.x / l, ax.y / l, ax.z / l)
            }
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
        // the player LEDs' glow: the slot's own surfaces near the LED row, drawn again with a per-LED gaussian (gen_ledhalo.py)
        Node {
            id: ledPatchRoot
            scale: Qt.vector3d(100, 100, 100)
            eulerRotation: Qt.vector3d(90, 0, 0)
            RuntimeLoader {
                id: ledPatchLoader
                source: Qt.resolvedUrl("halo_patches_led.glb")
                onStatusChanged: if (status === RuntimeLoader.Success) Qt.callLater(root.finishLedPatches)
            }
        }
        // the lightbar halo: the slot's own surfaces near the strip, drawn a second time with the line-light shader (gen_lbhalo.py)
        Node {
            id: patchRoot
            scale: Qt.vector3d(100, 100, 100)
            eulerRotation: Qt.vector3d(90, 0, 0)
            RuntimeLoader {
                id: patchLoader
                source: Qt.resolvedUrl("halo_patches.glb")
                onStatusChanged: if (status === RuntimeLoader.Success) Qt.callLater(root.finishPatches)
            }
        }
    }

    // ---------------------------------------------------------------------------------- colourways
    // group -> [node names, material names]; a mesh joins the first matching group (the same table as colourway.js GROUPS)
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
        face_symbols: [["btn_circle", "btn_cross", "btn_square", "btn_triangle"], ["face_button_core"]],
        face_caps: [["btn_circle", "btn_cross", "btn_square", "btn_triangle"], ["face_button_glass"]],
        dpad: [["dpad_up", "dpad_down", "dpad_left", "dpad_right"], ["dpad_1011"]],
        dpad_symbols: [["dpad_up", "dpad_down", "dpad_left", "dpad_right"], ["dpad_core", "face_button_core"]],   // the importer merges identical materials: the D-pad's core/glass arrive under the face buttons' names
        dpad_caps: [["dpad_up", "dpad_down", "dpad_left", "dpad_right"], ["dpad_glass", "face_button_glass"]],
        create_options: [["btn_create", "btn_options"], ["small_button_gloss_1011", "small_button_gloss_core"]],
        small_buttons: [["btn_ps"], ["small_button_gloss_1011", "small_button_gloss_core"]],
        mute_button: [["btn_mute"], ["base_core_1011", "base_parts_1001"]],
        lightbar_diffuser: [["lightbar_left", "lightbar_right"], ["lightbar_left", "lightbar_right"]],
        back_label: [["back_label"], ["back_label_ink"]]
    })
    readonly property var inkGroups: ["face_symbols", "dpad_symbols"]
    readonly property var capGroups: ["face_caps", "dpad_caps"]
    property var slots: []        // {model, index, group, matName, node, orig}
    property var halos: []        // glow shells (lightbar_*_glow) with their additive material
    property var patchModels: []  // halo_patches.glb models (the surface halo)
    property var lbHaloMat: null
    property real lbLevel: 1.0    // 0 = light bar off (leak audit: on/off diff); scales emissive + halo
    // ---- player LEDs + mute LED (round 2): lights.js. ledMask bit i = player LED i (bit 0 leftmost), ledLevel the brightness setting (LED_LEVELS 0.18/0.45/1),
    // muteLed 0 off / 1 on. Defaults = the app's idle-with-controller look (player 1 = the middle LED), mute off.
    property int ledMask: 4
    property real ledLevel: 1.0
    property int muteLed: 0
    property real ledStrength: 1.45      // LIGHT_STRENGTH.led (emission peak, before the pill shape)
    property real muteStrength: 0.72     // LIGHT_STRENGTH.mute
    property real ledGain: 0.42          // GLOW_GAIN.led
    property vector3d muteOn: Qt.vector3d(1.0, 0.355, 0.012)   // lights.js MUTE_ON (linear)
    property var ledSlots: []            // [{s: slot, i: led index}] player LEDs (own cloned materials)
    property var muteSlot: null
    property var ledPatchModels: []
    property var ledHaloMat: null
    Texture { id: ledPillTex; source: "led_pill.png"; generateMipmaps: false; tilingModeHorizontal: Texture.ClampToEdge; tilingModeVertical: Texture.ClampToEdge }
    property var ledHaloComp: Qt.createComponent("LedHaloMaterial.qml")
    onLedMaskChanged: applyLeds()
    onLedLevelChanged: applyLeds()
    onLedGainChanged: applyLedHalo()
    onMuteLedChanged: applyLeds()
    function setupLeds() {
        var ls = [], ms = null
        for (var i = 0; i < slots.length; i++) {
            var s = slots[i]
            var m = /^player_led_(\d)$/.exec(s.node)
            if (m) {
                var c = cloneMaterial(s.orig)
                c.emissiveMap = ledPillTex
                setSlotMaterial(s, c)
                ls.push({s: s, i: parseInt(m[1]), mat: c})
            } else if (s.node === "mute_led" && s.group === "") {
                var cm = cloneMaterial(s.orig)
                setSlotMaterial(s, cm)
                ms = {s: s, mat: cm}
            }
        }
        ledSlots = ls
        muteSlot = ms
        applyLeds()
    }
    function ledOn(i) { return (ledMask >> i) & 1 }
    function applyLeds() {
        for (var k = 0; k < ledSlots.length; k++) {
            var e = ledSlots[k], v = ledOn(e.i) * ledLevel * ledStrength
            e.mat.emissiveFactor = Qt.vector3d(v, v, v)
        }
        if (muteSlot) {
            var mk = muteLed ? muteStrength : 0
            muteSlot.mat.emissiveFactor = Qt.vector3d(muteOn.x * mk, muteOn.y * mk, muteOn.z * mk)
        }
        applyLedHalo()
    }
    function finishLedPatches() {
        var models = []
        walk(ledPatchLoader, [], models)
        ledPatchModels = models.map(function (m) { return m.node })
        applyLedHalo()
    }
    function applyLedHalo() {
        if (ledPatchModels.length === 0) return
        if (!ledHaloMat) ledHaloMat = ledHaloComp.createObject(root)
        ledHaloMat.gain = ledGain * ledLevel
        ledHaloMat.km = muteLed ? 1 : 0
        ledHaloMat.muteCol = muteOn
        ledHaloMat.k0 = ledOn(0); ledHaloMat.k1 = ledOn(1); ledHaloMat.k2 = ledOn(2); ledHaloMat.k3 = ledOn(3); ledHaloMat.k4 = ledOn(4)
        for (var i = 0; i < ledPatchModels.length; i++) {
            var m = ledPatchModels[i]
            m.castsShadows = false
            m.receivesShadows = false
            m.materials = [ledHaloMat]
            m.visible = glowOn
            m.pickable = false
        }
    }
    property bool leakControl: false   // leak-audit positive control: deliberately lets the light bar level bleed into the touchpad emissive
    property real keyOn: 1.0      // 0 = key + rim directional lights off (leak audit)
    property real haloK: 0.4      // GLOW_GAIN.lightbar
    Texture { id: lbFadeTex; source: "lb_fade.png"; generateMipmaps: false; tilingModeHorizontal: Texture.ClampToEdge; tilingModeVertical: Texture.ClampToEdge }
    Texture { id: lbDimTex; source: "lb_dim.png"; generateMipmaps: false; tilingModeHorizontal: Texture.ClampToEdge; tilingModeVertical: Texture.ClampToEdge }
    property var lbHaloComp: Qt.createComponent("LbHaloMaterial.qml")
    property var lightbarMats: []

    function lin(hex) {
        var c = Qt.color(hex)
        function f(x) { return x <= 0.04045 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4) }
        return Qt.vector3d(f(c.r), f(c.g), f(c.b))
    }

    // Qt's rough-metal lobe reads dimmer/more diffuse than three.js's: coloured metals get a lower roughness (metalRoughMul at full saturation),
    // neutral metals (sterling silver) keep theirs (a lower one turns satin silver into chrome)
    function satOf(l) { var mx = Math.max(l.x, l.y, l.z), mn = Math.min(l.x, l.y, l.z); return mx > 0 ? (mx - mn) / mx : 0 }
    function metalRoughOf(r, l) { return Math.min(1, r * (1 - (1 - metalRoughMul) * satOf(l))) }
    function msBoost(c, m, sat) { return Math.min(1, c * (1 + metalComp * (metalCompNeutral + (1 - metalCompNeutral) * sat) * (0.04 + (c - 0.04) * m))) }
    function srgbOf(v) {
        function f(x) { return x <= 0.0031308 ? x * 12.92 : 1.055 * Math.pow(x, 1 / 2.4) - 0.055 }
        return Qt.rgba(f(v.x), f(v.y), f(v.z), 1)
    }

    function walk(n, ancestors, out) {
        if (!n) return
        var names = ancestors.slice()
        if (n.objectName) names.push(n.objectName)
        if (n.materials !== undefined) out.push({node: n, anc: names})
        if (n.children) for (var i = 0; i < n.children.length; i++) walk(n.children[i], names, out)
    }

    function finishLoad() {
        indexModel(loader)
        applyColourway(colourway)
        applyLightbar()
        setupLeds()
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
                var grp = "", nodeName = anc[anc.length - 1]
                for (var g in groups) {
                    var spec = groups[g]
                    var nodeOk = false
                    for (var a = 0; a < anc.length && !nodeOk; a++) nodeOk = spec[0].indexOf(anc[a]) >= 0
                    if (nodeOk && spec[1].indexOf(matName) >= 0) { grp = g; break }
                }
                slotList.push({model: m, index: j, group: grp, matName: matName, node: nodeName, anc: anc, orig: mat})
                dump.push(nodeName + ":" + matName + "->" + grp)
            }
        }
        for (var pm = 0; pm < models.length; pm++) models[pm].node.pickable = true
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
    property var inkComp: Qt.createComponent("InkMaterial.qml")
    property var glassComp: Qt.createComponent("GlassMaterial.qml")
    property var haloComp: Qt.createComponent("HaloMaterial.qml")
    property var logoComp: Qt.createComponent("LogoMaterial.qml")
    property var overlayTex: ({})

    function setSlotMaterial(s, mat) {
        if (s.model.materials[s.index] === mat) return
        var arr = []
        for (var k = 0; k < s.model.materials.length; k++) arr.push(s.model.materials[k])
        arr[s.index] = mat
        s.model.materials = arr
    }
    function ovTex(file) {
        if (!overlayTex[file]) overlayTex[file] = Qt.createQmlObject('import QtQuick3D; Texture { flipV: false }', root, "ov")
        overlayTex[file].source = Qt.resolvedUrl("../../src/dualsense_health/ui/view3d/web/colourways/" + file)
        return overlayTex[file]
    }

    function applyColourway(name) {
        colourway = name
        var cw = colourways[name]
        if (!cw || slots.length === 0) return
        for (var i = 0; i < slots.length; i++) {
            var s = slots[i]
            if (!s.group) continue
            var spec = cw.groups[s.group] || {}
            if (cw.symbol_tint && inkGroups.indexOf(s.group) >= 0 && !spec.color) spec = Object.assign({}, spec, {color: cw.symbol_tint})
            if (inkGroups.indexOf(s.group) >= 0) { applyInk(s, spec); continue }
            if (capGroups.indexOf(s.group) >= 0) { applyGlass(s, spec); continue }
            if (s.group === "small_buttons" && s.node === "btn_ps" && s.matName === "small_button_gloss_core" && spec.logo && spec.logo.length === 4) {
                applyLogo(s, spec); continue
            }
            var key = s.group + "|" + s.matName
            var mat = ownMats[key]
            if (!mat) { mat = cloneMaterial(s.orig); ownMats[key] = mat }
            setSlotMaterial(s, mat)

            // every key is (re)set on every apply: null / missing = the model's own value, so no state leaks between colourways
            mat.baseColor = spec.color ? spec.color : s.orig.baseColor
            if (spec.texture === "none") mat.baseColorMap = null
            else if (spec.texture && spec.texture !== "model") mat.baseColorMap = ovTex(spec.texture)
            else mat.baseColorMap = s.orig.baseColorMap
            mat.metalnessMap = spec.metal_map === "none" ? null : s.orig.metalnessMap
            mat.roughness = present(spec.roughness) ? Math.min(1, spec.roughness) : s.orig.roughness
            mat.metalness = present(spec.metalness) ? spec.metalness : s.orig.metalness
            mat.clearcoatAmount = present(spec.clearcoat) ? spec.clearcoat : s.orig.clearcoatAmount
            if (mat.metalness > 0.3 && mat.metalness < 0.99 && mat.clearcoatAmount > 0) mat.clearcoatAmount = Math.min(1, mat.clearcoatAmount * ccBoost)
            mat.clearcoatRoughnessAmount = present(spec.clearcoat_roughness) ? spec.clearcoat_roughness : s.orig.clearcoatRoughnessAmount
            if (present(spec.opacity) && spec.opacity < 1) { mat.alphaMode = PrincipledMaterial.Blend; mat.opacity = spec.opacity }
            else { mat.alphaMode = s.orig.alphaMode; mat.opacity = s.orig.opacity }
            mat.emissiveFactor = s.orig.emissiveFactor
            // the printed back label is an alpha-masked decal in the master (alphaTest 0.5). A cloned Qt material with alphaMode Mask does not
            // discard (it drew the whole quad as a dark rectangle); alpha-BLEND of the same RGBA texture gives the print with smooth edges.
            if (s.group === "back_label") mat.alphaMode = PrincipledMaterial.Blend
            if (s.group === "lightbar_diffuser") {
                // the master's analytic fade (lights.js dsFade: smooth onset at the top, full along the leg, zero-slope tail to 0 before the end),
                // baked as a LUT along u; the diffuse dims where the strip is lit (STRIP_DIM) so it reads as light, not grey plastic
                mat.emissiveMap = lbFadeTex
                mat.baseColorMap = lbDimTex
                mat.specularAmount = 0.3   // round 2 (SlotLink): the unlit tail must not out-shine the slot around it (a pale hard-edged wedge)
                lightbarMats.indexOf(mat) < 0 && lightbarMats.push(mat)
            }
            else if (mat.metalness > 0.3 && mat.metalness < 0.99) {   // metallic coat colourways (cobalt 0.7, volcanic 0.7, sterling 0.6)
                // multiple-scattering energy compensation (three.js has it, Qt's specular does not: its rough metals read 15-25 % dark and flat).
                // Per channel, MULTIPLICATIVE on the colour so it scales the coloured specular and the diffuse together and never lifts the
                // shadows (the old flat emissive fill did, which washed the colours into "glossy plastic"): kms = 1 + comp * F0, F0 = mix(0.04, c, metalness)
                var l = lin(mat.baseColor), m = mat.metalness
                mat.roughness = metalRoughOf(mat.roughness, l)
                if (metalRoughFixed > 0) { mat.roughnessMap = null; mat.roughness = metalRoughFixed }
                if (metalCcRough > 0) mat.clearcoatRoughnessAmount = metalCcRough   // a soft, wide coat (satin sheen) instead of the spec's tight 0.08 mirror coat   // round 2: one broad, soft (satin) lobe instead of the model's roughness map
                mat.baseColor = srgbOf(Qt.vector3d(msBoost(l.x, m, satOf(l)), msBoost(l.y, m, satOf(l)), msBoost(l.z, m, satOf(l))))
                if (metalFill > 0) { var k = metalFill * m * (1 - satOf(l)); mat.emissiveFactor = Qt.vector3d(l.x * k, l.y * k, l.z * k) }
            }
        }
        applyLightbar()
    }

    function applyInk(s, spec) {
        var key = "ink|" + s.node + "|" + s.matName
        var mat = ownMats[key]
        if (!mat) {
            mat = inkComp.createObject(root)
            mat.atlas.texture = s.orig.baseColorMap
            mat.specAmt = s.orig.specularAmount
            mat.objectName = s.matName
            ownMats[key] = mat
        }
        setSlotMaterial(s, mat)
        mat.bodyColor = lin(spec.color || "#FFFFFF")
        var ink = (spec.ink_by_node && spec.ink_by_node[s.node]) || spec.ink
        mat.inkOn = ink ? 1 : 0
        mat.inkColor = lin(ink || "#FFFFFF")
        mat.rough = present(spec.roughness) ? spec.roughness : s.orig.roughness
    }

    function applyLogo(s, spec) {
        var key = "logo|" + s.node
        var mat = ownMats[key]
        if (!mat) { mat = logoComp.createObject(root); mat.atlas.texture = s.orig.baseColorMap; ownMats[key] = mat }
        setSlotMaterial(s, mat)
        mat.bodyColor = lin(spec.color || "#FFFFFF")
        mat.ccAmt = present(spec.clearcoat) ? spec.clearcoat : 0.8
        mat.ccRough = present(spec.clearcoat_roughness) ? spec.clearcoat_roughness : 0.05
        mat.logo0 = lin(spec.logo[0]); mat.logo1 = lin(spec.logo[1]); mat.logo2 = lin(spec.logo[2]); mat.logo3 = lin(spec.logo[3])
    }

    function applyGlass(s, spec) {
        var key = "glass|" + s.node + "|" + s.matName
        var mat = ownMats[key]
        if (!mat) { mat = glassComp.createObject(root); ownMats[key] = mat }
        setSlotMaterial(s, mat)
        mat.capColor = lin(spec.color || "#F7F8FA")
        mat.capAlpha = spec.opacity !== undefined && spec.opacity !== null ? spec.opacity : 0.1
        mat.rough = present(spec.roughness) ? spec.roughness : s.orig.roughness
        mat.ccRough = present(spec.clearcoat_roughness) ? spec.clearcoat_roughness : 0.02
        mat.ccAmt = present(spec.clearcoat) ? spec.clearcoat : 1.0
        mat.glassBoost = root.glassBoost
    }

    // light bar: the importer drops KHR_materials_emissive_strength (3 on the shipped lightbar): restore the master's
    // LIGHT_STRENGTH.lightbar (peak channel ~1.25 after Neutral), and drive the halo shells (additive) from the same colour
    function applyLightbar() {
        var ef = Qt.vector3d(lbColor.x * lbStrength * lbLevel, lbColor.y * lbStrength * lbLevel, lbColor.z * lbStrength * lbLevel)
        for (var i = 0; i < slots.length; i++) {
            var s = slots[i]
            var cur = s.model.materials[s.index]
            if (s.group === "lightbar_diffuser") cur.emissiveFactor = ef
            else if (leakControl && s.group === "touchpad") cur.emissiveFactor = Qt.vector3d(ef.x * 0.3, ef.y * 0.3, ef.z * 0.3)
            else if (s.node === "lightbar_left_glow" || s.node === "lightbar_right_glow") {
                // the v2-v5 floating shells are retired (their quads clipped through the shell and showed their edges): zero scale, not
                // visible=false (a hidden model inside a RuntimeLoader subtree made the idle CPU jump in the first report)
                s.model.scale = Qt.vector3d(0, 0, 0)
            }
        }
        applyPatches()
    }
    function finishPatches() {
        var models = []
        walk(patchLoader, [], models)
        patchModels = models.map(function (m) { return m.node })
        applyPatches()
    }
    function applyPatches() {
        if (patchModels.length === 0) return
        if (!lbHaloMat) lbHaloMat = lbHaloComp.createObject(root)
        lbHaloMat.gain = haloK * haloGain * lbLevel
        for (var i = 0; i < patchModels.length; i++) {
            var m = patchModels[i]
            m.castsShadows = false
            m.receivesShadows = false
            m.materials = [lbHaloMat]
            m.visible = glowOn
            m.pickable = false
        }
    }
    onGlowOnChanged: applyLightbar()
    onHaloGainChanged: applyLightbar()
    onLbStrengthChanged: applyLightbar()
    onLbLevelChanged: applyLightbar()
    onLeakControlChanged: applyLightbar()


    // ---------------------------------------------------------------------------------- leak audit (leak.py)
    signal leakDone(string json)
    // pts = [[x, y], ...] in view pixels: the frontmost pickable model, its scene position (cm), normal and distance at each
    function leakPick(pts) {
        var out = []
        for (var i = 0; i < pts.length; i++) {
            var r = view.pick(pts[i][0], pts[i][1])
            if (!r || !r.objectHit) { out.push({hit: false}); continue }
            var p = r.scenePosition, n = r.sceneNormal
            out.push({hit: true, node: r.objectHit.objectName || "", p: [p.x, p.y, p.z], n: n ? [n.x, n.y, n.z] : null, d: r.distance})
        }
        leakDone(JSON.stringify(out))
    }

    // ---------------------------------------------------------------------------------- completeness audit (audit.py)
    signal auditDone(string json)
    function near(a, b, e) { return Math.abs(a - b) <= (e === undefined ? 0.006 : e) }
    function colEq(c, hex) { var q = Qt.color(hex); return near(c.r, q.r) && near(c.g, q.g) && near(c.b, q.b) }
    function vecEq(v, hex) { var l = lin(hex); return near(v.x, l.x, 0.004) && near(v.y, l.y, 0.004) && near(v.z, l.z, 0.004) }
    function matKind(m) { return m.capAlpha !== undefined ? "glass" : m.logo0 !== undefined ? "logo" : m.inkOn !== undefined ? "ink" : "pbr" }
    function isMetalCoat(m, s) { return m.metalness > 0.3 && m.metalness < 0.99 && s.group !== "lightbar_diffuser" }
    function present(v) { return v !== null && v !== undefined }

    // null = applied; a string = why not
    function checkKey(s, k, v, spec, cw) {
        var m = s.model.materials[s.index], kind = matKind(m), o = s.orig
        if (m === o) return "slot still holds the glTF material"
        switch (k) {
        case "color":
            if (kind === "pbr") {
                var wantC = v
                if (isMetalCoat(m, s)) { var lv = lin(v); wantC = srgbOf(Qt.vector3d(msBoost(lv.x, m.metalness, satOf(lv)), msBoost(lv.y, m.metalness, satOf(lv)), msBoost(lv.z, m.metalness, satOf(lv)))) }   // energy compensation
                return colEq(m.baseColor, wantC) ? null : "baseColor " + m.baseColor + " != " + wantC
            }
            var cv = kind === "glass" ? m.capColor : m.bodyColor
            return vecEq(cv, v) ? null : "colour " + cv + " != lin(" + v + ")"
        case "texture":
            if (kind === "pbr") {
                if (v === "none") return s.group === "lightbar_diffuser" ? (m.baseColorMap === lbDimTex ? null : "strip dim LUT not bound") : (m.baseColorMap === null ? null : "map not dropped")
                if (v === "model") return m.baseColorMap === o.baseColorMap ? null : "map not the model's"
                return (m.baseColorMap && String(m.baseColorMap.source).indexOf(v) >= 0) ? null : "overlay " + v + " not bound"
            }
            if (kind === "glass") return v === "none" ? null : "glass cap cannot take a map"
            return v === "model" ? null : "custom material cannot drop/replace the atlas"
        case "roughness":
            if (kind === "pbr") return near(m.roughness, present(v) ? (isMetalCoat(m, s) ? (metalRoughFixed > 0 ? metalRoughFixed : metalRoughOf(Math.min(1, v), lin(spec.color || "#FFFFFF"))) : Math.min(1, v)) : o.roughness) ? null : "roughness " + m.roughness
            if (kind === "logo") return !present(v) ? null : "logo roughness is fixed"
            return near(m.rough, present(v) ? v : o.roughness !== undefined ? o.roughness : m.rough) ? null : "rough " + m.rough
        case "metalness":
            if (kind === "pbr") return near(m.metalness, present(v) ? v : o.metalness) ? null : "metalness " + m.metalness
            return (!present(v) || v === 0) ? null : "custom materials are non-metal"
        case "clearcoat":
            if (kind === "pbr") return near(m.clearcoatAmount, present(v) ? ((m.metalness > 0.3 && m.metalness < 0.99 && v > 0) ? Math.min(1, v * ccBoost) : v) : o.clearcoatAmount) ? null : "clearcoat " + m.clearcoatAmount
            if (kind === "ink") return (!present(v) || v === 0) ? null : "ink material has no coat"
            return near(m.ccAmt, present(v) ? v : m.ccAmt) ? null : "ccAmt " + m.ccAmt
        case "clearcoat_roughness":
            if (kind === "pbr") return (near(m.clearcoatAmount, 0, 1e-4) || near(m.clearcoatRoughnessAmount, (isMetalCoat(m, s) && metalCcRough > 0) ? metalCcRough : (present(v) ? v : o.clearcoatRoughnessAmount))) ? null : "ccRough " + m.clearcoatRoughnessAmount
            if (kind === "ink") return (!present(spec.clearcoat) || spec.clearcoat === 0) ? null : "ink material has no coat"
            return near(m.ccRough, present(v) ? v : m.ccRough) ? null : "ccRough " + m.ccRough
        case "opacity":
            if (kind === "glass") return near(m.capAlpha, present(v) ? v : 0.1) ? null : "capAlpha " + m.capAlpha
            if (kind === "pbr") return (!present(v) || v >= 1) ? (near(m.opacity, o.opacity) ? null : "opacity changed") : (near(m.opacity, v) && m.alphaMode === PrincipledMaterial.Blend ? null : "opacity " + m.opacity)
            return (!present(v) || v >= 1) ? null : "custom opaque material"
        case "metal_map":
            if (v === "none") return kind !== "pbr" ? null : (m.metalnessMap === null ? null : "metalness map kept")
            return null
        case "ink":
            if (kind !== "ink") return "not an ink material"
            var want = (spec.ink_by_node && spec.ink_by_node[s.node]) || v
            return (m.inkOn === 1 && vecEq(m.inkColor, want)) ? null : "ink " + m.inkColor + " != " + want
        case "ink_by_node":
            if (kind !== "ink") return "not an ink material"
            var w2 = spec.ink_by_node[s.node]
            return (!w2 || (m.inkOn === 1 && vecEq(m.inkColor, w2))) ? null : "node ink " + m.inkColor
        case "logo":
            if (kind !== "logo") return "logo pieces not painted"
            return (vecEq(m.logo0, v[0]) && vecEq(m.logo1, v[1]) && vecEq(m.logo2, v[2]) && vecEq(m.logo3, v[3])) ? null : "logo colours differ"
        case "_target":
            return "DOC"
        }
        return "UNKNOWN KEY (no code path)"
    }

    function auditOne(name) {
        var cw = colourways[name], res = {name: name, keys: [], counts: {}}
        for (var i = 0; i < slots.length; i++) if (slots[i].group) res.counts[slots[i].group] = (res.counts[slots[i].group] || 0) + 1
        function rec(g, k, st, msg) { res.keys.push({g: g, k: k, s: st, m: msg || ""}) }
        for (var g in cw.groups) {
            var spec = cw.groups[g], members = []
            for (var i2 = 0; i2 < slots.length; i2++) if (slots[i2].group === g) members.push(slots[i2])
            if (members.length === 0) { rec(g, "*", "nomember", "no mesh in this model"); continue }
            for (var k in spec) {
                var v = spec[k], bad = null, seen = 0
                for (var j = 0; j < members.length && !bad; j++) {
                    var s = members[j]
                    if (k === "logo" && !(s.node === "btn_ps" && s.matName === "small_button_gloss_core")) continue   // master paints only the core mesh
                    if ((k === "ink" || k === "ink_by_node") && inkGroups.indexOf(g) < 0) { bad = "ink on a non-symbol group"; break }
                    var r = checkKey(s, k, v, spec, cw)
                    seen++
                    if (r) bad = r
                }
                if (bad === "DOC") rec(g, k, "doc", "documentation key, ignored by the master too")
                else if (bad) rec(g, k, "FAIL", bad)
                else rec(g, k, "ok", "")
            }
        }
        if (cw.symbol_tint) {
            for (var gi = 0; gi < inkGroups.length; gi++) {
                var gg = inkGroups[gi], bad2 = null
                if (cw.groups[gg] && cw.groups[gg].color) continue
                for (var q = 0; q < slots.length; q++) if (slots[q].group === gg && !vecEq(slots[q].model.materials[slots[q].index].bodyColor, cw.symbol_tint)) bad2 = "tint not applied"
                rec(gg, "symbol_tint", bad2 ? "FAIL" : "ok", bad2 || "")
            }
        } else rec("*", "symbol_tint", "nullkey", "null in this colourway (master: no-op)")
        // runtime emissive of the light bar (not a JSON key; the master drives it from lights.js)
        var eb = null
        for (var z = 0; z < slots.length; z++) if (slots[z].group === "lightbar_diffuser") {
            var em = slots[z].model.materials[slots[z].index].emissiveFactor
            if (!near(em.z, lbColor.z * lbStrength, 0.01)) eb = "emissive " + em
        }
        rec("lightbar_diffuser", "emissive(runtime)", eb ? "FAIL" : "ok", eb || "")
        var hb = patchModels.length === 0 ? "no halo patch models loaded" : null
        for (var hp = 0; hp < patchModels.length && !hb; hp++) if (patchModels[hp].materials[0] !== lbHaloMat) hb = "patch without the halo material"
        rec("lightbar_diffuser", "halo_patches(runtime)", hb ? "FAIL" : "ok", hb || "")
        return res
    }

    function audit() {
        var keep = colourway, out = []
        for (var n in colourways) { applyColourway(n); out.push(auditOne(n)) }
        applyColourway(keep)
        auditDone(JSON.stringify(out))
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
            if (root.useLook) { root.useLook = false; root.syncRig() }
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
