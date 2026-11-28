import QtQuick
import QtQuick3D

Item {
    id: root
    property var drumGeometry: null
    property var paperData: null
    property real drumRadius: 95.5
    property real drumWidth: 300
    property real drumAngle: 0
    property real needleX: 0
    property real carriageX: 0
    property bool writing: false
    property real pitch: -22
    property real yaw: -24
    property real distance: 620
    property real targetX: 0

    View3D {
        anchors.fill: parent
        environment: SceneEnvironment {
            clearColor: "#0b0e14"
            backgroundMode: SceneEnvironment.Color
            antialiasingMode: SceneEnvironment.MSAA
            antialiasingQuality: SceneEnvironment.High
        }

        Node {
            position: Qt.vector3d(root.targetX, -8, 0)
            eulerRotation: Qt.vector3d(root.pitch, root.yaw, 0)
            PerspectiveCamera {
                position: Qt.vector3d(0, 0, root.distance)
                fieldOfView: 40
                clipNear: 5
                clipFar: 6000
            }
        }

        DirectionalLight {
            eulerRotation: Qt.vector3d(-38, -22, 0)
            brightness: 0.95
            ambientColor: Qt.rgba(0.34, 0.33, 0.33, 1)
            castsShadow: true
            shadowFactor: 55
            shadowMapQuality: Light.ShadowMapQualityHigh
            shadowMapFar: 2000
            shadowBias: 12
        }
        DirectionalLight {
            eulerRotation: Qt.vector3d(12, 55, 0)
            brightness: 0.3
            color: "#b8c6ff"
        }

        PrincipledMaterial { id: steel; baseColor: "#aab1bd"; metalness: 0.75; roughness: 0.35 }
        PrincipledMaterial { id: darkMetal; baseColor: "#2a303c"; metalness: 0.5; roughness: 0.45 }
        PrincipledMaterial { id: brass; baseColor: "#c49a45"; metalness: 0.8; roughness: 0.32 }
        PrincipledMaterial { id: wood; baseColor: "#3a2619"; roughness: 0.6 }

        // rotating drum: paper, end flanges, axle and a registration screw
        Node {
            eulerRotation.x: root.drumAngle
            Model {
                geometry: root.drumGeometry
                materials: PrincipledMaterial {
                    roughness: 0.92
                    baseColorMap: Texture {
                        textureData: root.paperData
                        generateMipmaps: true
                        mipFilter: Texture.Linear
                    }
                }
            }
            Repeater3D {
                model: [-1, 1]
                Node {
                    x: modelData * (root.drumWidth / 2 + 5)
                    Model {
                        source: "#Cylinder"
                        eulerRotation.z: 90
                        scale: Qt.vector3d((root.drumRadius + 3) / 50, 0.1, (root.drumRadius + 3) / 50)
                        materials: brass
                    }
                    Model {
                        source: "#Cylinder"
                        x: modelData * 6
                        eulerRotation.z: 90
                        scale: Qt.vector3d(0.42, 0.05, 0.42)
                        materials: steel
                    }
                    Model {
                        source: "#Cube"
                        x: modelData * 9
                        y: 12
                        scale: Qt.vector3d(0.03, 0.07, 0.07)
                        materials: darkMetal
                    }
                }
            }
            Model {
                source: "#Cylinder"
                eulerRotation.z: 90
                scale: Qt.vector3d(0.14, (root.drumWidth + 96) / 100, 0.14)
                materials: steel
            }
        }

        // bearing supports
        Repeater3D {
            model: [-1, 1]
            Node {
                x: modelData * (root.drumWidth / 2 + 34)
                Model {
                    source: "#Cube"
                    y: -(root.drumRadius + 22) / 2
                    scale: Qt.vector3d(0.14, (root.drumRadius + 22) / 100, 0.5)
                    materials: darkMetal
                }
                Model {
                    source: "#Cylinder"
                    eulerRotation.z: 90
                    scale: Qt.vector3d(0.36, 0.18, 0.36)
                    materials: steel
                }
            }
        }

        // instrument base
        Model {
            source: "#Cube"
            position: Qt.vector3d(0, -root.drumRadius - 34, 20)
            scale: Qt.vector3d((root.drumWidth + 140) / 100, 0.24, (2 * root.drumRadius + 100) / 100)
            materials: wood
        }
        Model {
            source: "#Cube"
            position: Qt.vector3d(0, -root.drumRadius - 50, 20)
            scale: Qt.vector3d((root.drumWidth + 164) / 100, 0.1, (2 * root.drumRadius + 124) / 100)
            materials: darkMetal
        }

        // lead rail and posts for the stylus carriage
        Model {
            source: "#Cylinder"
            position: Qt.vector3d(0, -46, root.drumRadius + 52)
            eulerRotation.z: 90
            scale: Qt.vector3d(0.07, (root.drumWidth + 60) / 100, 0.07)
            materials: steel
        }
        Repeater3D {
            model: [-1, 1]
            Model {
                source: "#Cube"
                position: Qt.vector3d(modelData * (root.drumWidth / 2 + 28),
                                      -(root.drumRadius + 68) / 2, root.drumRadius + 52)
                scale: Qt.vector3d(0.08, (root.drumRadius - 24) / 100, 0.08)
                materials: darkMetal
            }
        }

        // carriage, pivot, arm and needle; the tip rests on the paper at angle 0
        Node {
            id: stylus
            x: root.carriageX
            Model {
                source: "#Cube"
                position: Qt.vector3d(0, -46, root.drumRadius + 52)
                scale: Qt.vector3d(0.22, 0.18, 0.18)
                materials: darkMetal
            }
            Model {
                source: "#Cylinder"
                position: Qt.vector3d(0, -30, root.drumRadius + 52)
                scale: Qt.vector3d(0.09, 0.2, 0.09)
                materials: brass
            }
            Node {
                id: arm
                readonly property real dx: root.needleX - root.carriageX
                readonly property real dy: 20
                readonly property real dz: -38
                position: Qt.vector3d(0, -20, root.drumRadius + 52)
                Node {
                    // yaw towards the deflected tip, then raise the arm
                    eulerRotation.y: Math.atan2(-arm.dx, -arm.dz) * 180 / Math.PI
                    Node {
                        readonly property real flat: Math.sqrt(arm.dx * arm.dx + arm.dz * arm.dz)
                        readonly property real len: Math.sqrt(flat * flat + arm.dy * arm.dy)
                        eulerRotation.x: Math.atan2(arm.dy, flat) * 180 / Math.PI
                        Model {
                            source: "#Cylinder"
                            z: -parent.len / 2
                            eulerRotation.x: 90
                            scale: Qt.vector3d(0.035, parent.len / 100, 0.035)
                            materials: brass
                        }
                    }
                }
            }
            Model {
                // needle: cone from the arm end to the paper surface
                source: "#Cone"
                position: Qt.vector3d(arm.dx, 0, root.drumRadius + 14)
                eulerRotation.x: -90
                scale: Qt.vector3d(0.05, 0.14, 0.05)
                materials: steel
            }
            Model {
                source: "#Sphere"
                position: Qt.vector3d(arm.dx, 0, root.drumRadius + 0.8)
                scale: Qt.vector3d(0.028, 0.028, 0.028)
                materials: PrincipledMaterial {
                    baseColor: root.writing ? "#c1121f" : "#6b7280"
                    roughness: 0.3
                }
            }
        }
    }

    MouseArea {
        anchors.fill: parent
        property real lastX: 0
        property real lastY: 0
        onPressed: (mouse) => { lastX = mouse.x; lastY = mouse.y }
        onPositionChanged: (mouse) => {
            root.yaw = Math.max(-100, Math.min(100, root.yaw - (mouse.x - lastX) * 0.35))
            root.pitch = Math.max(-85, Math.min(15, root.pitch - (mouse.y - lastY) * 0.35))
            lastX = mouse.x
            lastY = mouse.y
        }
        onWheel: (wheel) => {
            root.distance = Math.max(140, Math.min(2000, root.distance * Math.pow(0.999, wheel.angleDelta.y)))
        }
    }
}
