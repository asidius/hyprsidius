/*
    Noir Glass lock screen fader.
    Replaces KDE's WallpaperFader (Qt5Compat FastBlur + colour boost), which bands and stutters.
    Uses Qt 6 MultiEffect blur (GPU, smooth), turns the wallpaper monochrome, darkens it,
    and adds a fine grain layer so gradients never show steps.
    Same API as WallpaperFader so LockScreenUi.qml only needs the type name swapped.
    SPDX-License-Identifier: GPL-2.0-or-later
*/
import QtQuick
import QtQuick.Effects
import org.kde.kirigami as Kirigami

Item {
    id: fader
    property Item clock
    property Item mainStack
    property Item footer
    property Item source
    property real factor: 0
    property bool alwaysShowClock: false

    state: "on"

    Behavior on factor {
        NumberAnimation { duration: Kirigami.Units.longDuration * 2; easing.type: Easing.OutCubic }
    }

    // monochrome frosted wallpaper
    MultiEffect {
        anchors.fill: parent
        source: fader.source
        visible: fader.source !== null
        autoPaddingEnabled: false
        blurEnabled: true
        blurMax: 64
        blurMultiplier: 1.0
        blur: 0.35 + 0.65 * fader.factor
        saturation: -1.0
        brightness: -0.18 - 0.17 * fader.factor
        contrast: -0.05
    }

    // fine grain: dithers the blur so there is no colour banding
    Image {
        anchors.fill: parent
        source: Qt.resolvedUrl("noise.png")
        fillMode: Image.Tile
        smooth: false
        opacity: 0.05
    }

    states: [
        State {
            name: "on"
            PropertyChanges {
                mainStack.opacity: 1
                fader.factor: 1
                clock.shadow.opacity: 0
                clock.opacity: 1
            }
            PropertyChanges {
                target: footer
                opacity: 1
            }
        },
        State {
            name: "off"
            PropertyChanges {
                mainStack.opacity: 0
                fader.factor: 0
                clock.shadow.opacity: fader.alwaysShowClock ? 1 : 0
                clock.opacity: fader.alwaysShowClock ? 1 : 0
            }
            PropertyChanges {
                target: footer
                opacity: 0
            }
        }
    ]
    transitions: Transition {
        NumberAnimation {
            targets: [fader.mainStack, fader.footer, fader.clock]
            property: "opacity"
            duration: Kirigami.Units.longDuration
            easing.type: Easing.InOutQuad
        }
    }
}
