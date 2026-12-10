import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: win
    width: 1160; height: 780
    minimumWidth: 860; minimumHeight: 540
    visible: true
    title: "Hyprsidius"
    color: t.bg

    // ================================================================ design tokens
    QtObject {
        id: t
        readonly property color bg: "#0a0b0e"
        readonly property color panel: "#111217"
        readonly property color raised: "#16181e"
        readonly property color raised2: "#1c1e26"
        readonly property color hover: "#22252e"
        readonly property color line: "#1fffffff"
        readonly property color line2: "#0fffffff"
        readonly property color text: "#eceef3"
        readonly property color dim: "#8d909c"
        readonly property color faint: "#5a5d69"
        readonly property color accent: hs.theme.accent
        readonly property color accentText: hs.theme.accentText
        readonly property color danger: "#ff6b81"
        readonly property string ui: hs.uiFont
        readonly property string mono: hs.monoFont
    }
    palette.window: t.bg
    palette.windowText: t.text
    palette.text: t.text
    palette.base: t.raised
    palette.button: t.raised2
    palette.buttonText: t.text
    palette.highlight: t.accent
    palette.highlightedText: t.accentText
    palette.toolTipBase: t.raised2
    palette.toolTipText: t.text
    font.family: t.ui
    font.pixelSize: 14

    property string current: hs.nav.length ? hs.nav[0].key : ""
    property var currentNav: hs.nav.find(n => n.key === current) || ({})
    property string flashRow: ""

    function icon(name, col) { return "image://icon/" + name + (col ? "?" + col : "") }
    function go(key, row) {
        if (current !== key) { current = key; items.clear(); list.positionViewAtBeginning() }
        flashRow = row || ""
        reload()
        if (row) jumpTimer.restart()
    }

    // ---------------------------------------------------------------- page data
    // Rows are kept and updated in place (a refresh changes their numbers, not the rows themselves),
    // so live pages don't rebuild anything every few seconds.
    ListModel { id: items }
    function reload() {
        const secs = hs.sections(current)
        const flat = []
        for (const s of secs) {
            if (s.title || s.desc) flat.push({ kind: "head", key: "h:" + s.title, json: JSON.stringify(s),
                                               first: false, last: false })
            const n = (s.rows || []).length
            for (let i = 0; i < n; i++) {
                const r = s.rows[i]
                flat.push({ kind: "row", key: "r:" + r.id, json: JSON.stringify(r), first: i === 0, last: i === n - 1 })
            }
        }
        let same = flat.length === items.count
        for (let i = 0; same && i < flat.length; i++) same = items.get(i).key === flat[i].key
        if (!same) {
            items.clear()
            for (const f of flat) items.append(f)
            return
        }
        for (let i = 0; i < flat.length; i++) {
            const old = items.get(i)
            if (old.json !== flat[i].json || old.first !== flat[i].first || old.last !== flat[i].last)
                items.set(i, flat[i])
        }
    }
    Component.onCompleted: reload()

    Connections {
        target: hs
        function onToast(msg) { toast.show(msg) }
        function onPageDirty(key) { if (key === win.current) win.reload() }
    }
    Shortcut { sequence: "Ctrl+F"; onActivated: search.forceActiveFocus() }
    Shortcut { sequence: "Escape"; onActivated: { if (search.text) search.text = "" } }

    // ================================================================ backdrop: accent glow and a dot grid,
    // painted once per window size (nothing animates here, so it costs nothing afterwards)
    Canvas {
        anchors.fill: parent
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        onPaint: {
            const c = getContext("2d")
            c.reset()
            const cx = width * 0.72, cy = -40, r = Math.max(width, height) * 0.62
            const g = c.createRadialGradient(cx, cy, 0, cx, cy, r)
            const a = t.accent
            g.addColorStop(0, Qt.rgba(a.r, a.g, a.b, 0.13))
            g.addColorStop(0.45, Qt.rgba(a.r, a.g, a.b, 0.04))
            g.addColorStop(1, Qt.rgba(a.r, a.g, a.b, 0))
            c.fillStyle = g
            c.fillRect(0, 0, width, height)
            for (let y = 12; y < height; y += 24) {
                const fade = Math.max(0, 1 - y / (height * 0.8))
                if (fade <= 0) break
                c.fillStyle = Qt.rgba(1, 1, 1, 0.055 * fade)
                for (let x = 12; x < width; x += 24) c.fillRect(x, y, 1.5, 1.5)
            }
        }
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: 10
        spacing: 10

        // ================================================================ sidebar (floating)
        Rectangle {
            Layout.fillHeight: true
            Layout.preferredWidth: 248
            radius: 18
            color: t.panel
            border.width: 1; border.color: t.line2

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 12
                spacing: 12

                RowLayout {   // brand
                    spacing: 11
                    Layout.leftMargin: 6; Layout.topMargin: 6; Layout.bottomMargin: 2
                    Rectangle {
                        width: 34; height: 34; radius: 10
                        gradient: Gradient {
                            GradientStop { position: 0; color: Qt.lighter(t.accent, 1.25) }
                            GradientStop { position: 1; color: Qt.darker(t.accent, 1.35) }
                        }
                        Image { anchors.centerIn: parent; source: "../../icons/hyprsidius.svg"; sourceSize: Qt.size(22, 22) }
                    }
                    ColumnLayout {
                        spacing: 1
                        Label { text: "Hyprsidius"; color: t.text; font.pixelSize: 15; font.weight: Font.Black
                                font.letterSpacing: -0.2 }
                        Label { text: hs.osLabel.toUpperCase() + "  ·  v" + hs.version; color: t.faint
                                font.family: t.mono; font.pixelSize: 10; font.letterSpacing: 0.6 }
                    }
                }

                Rectangle {   // search
                    Layout.fillWidth: true
                    height: 40; radius: 12
                    color: search.activeFocus ? t.raised2 : t.raised
                    border.width: 1
                    border.color: search.activeFocus ? Qt.alpha(t.accent, 0.8) : t.line2
                    Behavior on border.color { ColorAnimation { duration: 140 } }
                    Image {
                        id: sIcon
                        anchors.left: parent.left; anchors.leftMargin: 12; anchors.verticalCenter: parent.verticalCenter
                        source: icon("system-search-symbolic", search.activeFocus ? t.accent : t.faint)
                        sourceSize: Qt.size(15, 15)
                    }
                    TextField {
                        id: search
                        anchors.left: sIcon.right; anchors.right: kbd.left; anchors.verticalCenter: parent.verticalCenter
                        anchors.leftMargin: 6; anchors.rightMargin: 6
                        placeholderText: "Search settings"
                        placeholderTextColor: t.faint
                        color: t.text; selectionColor: t.accent; selectedTextColor: t.accentText
                        background: null
                        font.pixelSize: 13
                        onTextChanged: results.model = hs.search(text)
                        Keys.onReturnPressed: if (results.count) results.itemAtIndex(0).open()
                        Keys.onDownPressed: results.forceActiveFocus()
                    }
                    Rectangle {
                        id: kbd
                        anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter
                        width: kl.implicitWidth + 10; height: 20; radius: 5
                        color: t.line2; border.color: t.line; visible: !search.text
                        Label { id: kl; anchors.centerIn: parent; text: "^F"; color: t.faint
                                font.family: t.mono; font.pixelSize: 10 }
                    }
                }

                // ---- pages, grouped
                ListView {
                    id: navList
                    visible: !search.text
                    Layout.fillWidth: true; Layout.fillHeight: true
                    clip: true
                    model: hs.nav
                    spacing: 1
                    boundsBehavior: Flickable.StopAtBounds
                    section.property: "group"
                    section.delegate: Item {
                        required property string section
                        width: navList.width; height: 34
                        Label {
                            anchors.left: parent.left; anchors.leftMargin: 10; anchors.bottom: parent.bottom
                            anchors.bottomMargin: 7
                            text: section.toUpperCase()
                            color: t.faint; font.family: t.mono; font.pixelSize: 10; font.letterSpacing: 1.6
                        }
                    }
                    delegate: Item {
                        id: nd
                        required property var modelData
                        readonly property bool sel: modelData.key === win.current
                        width: navList.width; height: 36
                        Rectangle {
                            anchors.fill: parent; radius: 10
                            color: nd.sel ? t.raised2 : nma.containsMouse ? Qt.alpha(t.text, 0.04) : "transparent"
                            border.width: nd.sel ? 1 : 0; border.color: t.line2
                            Behavior on color { ColorAnimation { duration: 120 } }
                        }
                        Rectangle {   // accent marker with a soft halo
                            visible: nd.sel
                            width: 6; height: 6; radius: 3; color: t.accent
                            anchors.right: parent.right; anchors.rightMargin: 13; anchors.verticalCenter: parent.verticalCenter
                            Rectangle { anchors.centerIn: parent; width: 16; height: 16; radius: 8
                                        color: t.accent; opacity: 0.18 }
                        }
                        RowLayout {
                            anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 30
                            spacing: 12
                            Image {
                                source: icon(nd.modelData.icon, nd.sel ? t.accent : t.dim)
                                sourceSize: Qt.size(16, 16)
                                opacity: nd.modelData.ready || nd.sel ? 1 : 0.55
                            }
                            Label {
                                Layout.fillWidth: true
                                text: nd.modelData.title
                                color: nd.sel ? t.text : nd.modelData.ready ? Qt.alpha(t.text, 0.82) : Qt.alpha(t.text, 0.5)
                                font.pixelSize: 13
                                font.weight: nd.sel ? Font.DemiBold : Font.Normal
                                elide: Text.ElideRight
                            }
                        }
                        MouseArea { id: nma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: win.go(nd.modelData.key) }
                    }
                }

                // ---- search results
                ListView {
                    id: results
                    visible: !!search.text
                    Layout.fillWidth: true; Layout.fillHeight: true
                    clip: true; spacing: 1
                    keyNavigationEnabled: true
                    Keys.onReturnPressed: if (currentItem) currentItem.open()
                    delegate: Item {
                        id: rd
                        required property var modelData
                        required property int index
                        function open() { win.go(modelData.key, modelData.row) }
                        width: results.width; height: 48
                        Rectangle {
                            anchors.fill: parent; radius: 10
                            color: rma.containsMouse || (results.activeFocus && results.currentIndex === rd.index)
                                   ? t.raised2 : "transparent"
                        }
                        ColumnLayout {
                            anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 8
                            spacing: 2
                            Item { Layout.fillHeight: true }
                            Label { text: rd.modelData.title; color: t.text; font.pixelSize: 13; elide: Text.ElideRight
                                    Layout.fillWidth: true }
                            Label { text: rd.modelData.where; color: t.faint; font.family: t.mono; font.pixelSize: 10
                                    elide: Text.ElideRight; Layout.fillWidth: true }
                            Item { Layout.fillHeight: true }
                        }
                        MouseArea { id: rma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: rd.open() }
                    }
                    Label {
                        visible: results.count === 0
                        anchors.horizontalCenter: parent.horizontalCenter; y: 28
                        text: "Nothing found"; color: t.faint
                    }
                }
            }
        }

        // ================================================================ page
        ListView {
            id: list
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true
            model: items
            cacheBuffer: 600
            boundsBehavior: Flickable.StopAtBounds
            readonly property real colW: Math.min(width - 72, 760)
            readonly property real colX: (width - colW) / 2
            ScrollBar.vertical: ScrollBar {
                visible: list.contentHeight > list.height + 1
                background: null
                contentItem: Rectangle { implicitWidth: 5; radius: 3; color: Qt.alpha(t.text, 0.16) }
            }

            header: Item {
                width: list.width; height: 160
                Image {   // big faint page icon as a watermark
                    x: list.colX + list.colW - 124; y: 18
                    source: win.currentNav.icon ? icon(win.currentNav.icon, t.text) : ""
                    sourceSize: Qt.size(124, 124); opacity: 0.04
                }
                Column {
                    x: list.colX; y: 34; width: list.colW
                    spacing: 6
                    Label { text: "// " + (win.currentNav.group || "").toUpperCase(); color: t.accent
                            font.family: t.mono; font.pixelSize: 11; font.letterSpacing: 1.6 }
                    Label { text: win.currentNav.title || ""; color: t.text; font.pixelSize: 36
                            font.weight: Font.Black; font.letterSpacing: -1.2 }
                    Label { text: win.currentNav.desc || ""; color: t.dim; font.pixelSize: 14
                            width: parent.width; wrapMode: Text.WordWrap }
                }
            }
            footer: Item { width: 1; height: 56 }

            delegate: Item {
                id: d
                required property int index
                required property string kind
                required property string json
                required property bool first
                required property bool last
                readonly property var info: JSON.parse(json)
                width: list.width
                height: kind === "head" ? head.height : rowItem.height

                // ---- section heading: SMALL CAPS ──────── count
                Item {
                    id: head
                    visible: d.kind === "head"
                    x: list.colX; width: list.colW
                    height: d.kind === "head" ? headCol.implicitHeight + 34 : 0
                    Column {
                        id: headCol
                        anchors.bottom: parent.bottom; anchors.bottomMargin: 12
                        width: parent.width
                        spacing: 6
                        RowLayout {
                            width: parent.width; spacing: 12
                            Label { text: (d.info.title || "").split(" · ")[0].toUpperCase(); color: t.dim
                                    font.family: t.mono; font.pixelSize: 11; font.letterSpacing: 1.6 }
                            Rectangle { Layout.fillWidth: true; height: 1; color: t.line2 }
                            Label { visible: (d.info.title || "").indexOf(" · ") > 0
                                    text: (d.info.title || "").split(" · ")[1] || ""
                                    color: t.accent; font.family: t.mono; font.pixelSize: 11 }
                        }
                        Label { visible: !!d.info.desc; text: d.info.desc || ""; color: t.dim; font.pixelSize: 13
                                width: parent.width; wrapMode: Text.WordWrap }
                    }
                }

                RowItem {
                    id: rowItem
                    objectName: "row"
                    visible: d.kind === "row"
                    x: list.colX; width: list.colW
                    row: d.kind === "row" ? d.info : ({})
                    first: d.first; last: d.last
                }
            }
        }
    }

    Timer {   // pages that change by themselves (Programs) refresh while shown and the window is active
        interval: Math.max(1, hs.live(win.current)) * 1000
        running: hs.live(win.current) > 0 && win.active && win.visibility !== Window.Minimized
        repeat: true
        onTriggered: win.reload()
    }
    Timer {
        id: jumpTimer; interval: 80
        onTriggered: {
            for (let i = 0; i < items.count; i++) {
                if (items.get(i).key === "r:" + win.flashRow) {
                    list.positionViewAtIndex(i, ListView.Center)
                    const it = list.itemAtIndex(i)
                    if (it) for (const c of it.children) if (c.objectName === "row") c.flash()
                    return
                }
            }
        }
    }

    // ================================================================ toast
    Rectangle {
        id: toast
        property string msg: ""
        function show(m) { msg = m; opacity = 1; hideTimer.restart() }
        x: 258 + (win.width - 268 - width) / 2
        anchors.bottom: parent.bottom; anchors.bottomMargin: 30
        width: Math.min(toastRow.implicitWidth + 36, win.width - 300); height: 44; radius: 14
        color: t.raised2; border.color: t.line
        opacity: 0; visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 180 } }
        RowLayout {
            id: toastRow
            anchors.centerIn: parent; spacing: 10
            Rectangle { width: 7; height: 7; radius: 4; color: t.accent }
            Label { text: toast.msg; color: t.text; font.pixelSize: 13; elide: Text.ElideRight
                    Layout.maximumWidth: win.width - 360 }
        }
        Timer { id: hideTimer; interval: 3200; onTriggered: toast.opacity = 0 }
    }

    // ================================================================ components
    component RowItem: Item {
        id: ri
        property var row: ({})
        property bool first: false
        property bool last: false
        function flash() { flashAnim.restart() }
        readonly property string type: row.type || ""
        implicitHeight: type === "process" ? 76 : type === "stat" ? 128 : type === "notice" ? 178
                      : Math.max(60, textCol.implicitHeight + 26)
        height: implicitHeight
        clip: true

        // one rounded panel per section: each row draws its slice of it
        Rectangle {
            x: 0; width: parent.width
            y: ri.first ? 0 : -20
            height: parent.height + (ri.first ? 0 : 20) + (ri.last ? 0 : 20)
            radius: 16
            color: t.raised
            border.width: 1; border.color: t.line2
        }
        Rectangle {   // hover and search flash
            id: hl
            anchors.fill: parent; anchors.margins: 1
            anchors.topMargin: ri.first ? 1 : 0; anchors.bottomMargin: ri.last ? 1 : 0
            radius: ri.first || ri.last ? 15 : 0
            color: ha.containsMouse && ri.type !== "stat" && ri.type !== "notice" ? Qt.alpha(t.text, 0.025) : "transparent"
            border.width: 0; border.color: t.accent
            SequentialAnimation {
                id: flashAnim
                PropertyAction { target: hl; property: "border.width"; value: 2 }
                ColorAnimation { target: hl; property: "color"; to: Qt.alpha(t.accent, 0.14); duration: 150 }
                PauseAnimation { duration: 1600 }
                ColorAnimation { target: hl; property: "color"; to: "transparent"; duration: 500 }
                PropertyAction { target: hl; property: "border.width"; value: 0 }
            }
        }
        Rectangle {   // accent edge on hover
            visible: ha.containsMouse && (ri.type === "process" || ri.type === "switch" || ri.type === "button")
            x: 1; width: 2; height: parent.height - 24; anchors.verticalCenter: parent.verticalCenter
            radius: 1; color: t.accent
        }
        MouseArea { id: ha; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.NoButton }
        Rectangle { visible: !ri.last; height: 1; color: t.line2
                    anchors.bottom: parent.bottom; anchors.left: parent.left; anchors.right: parent.right
                    anchors.leftMargin: 20; anchors.rightMargin: 20 }

        // ---- stat: big monospaced figure over a segmented meter
        ColumnLayout {
            visible: ri.type === "stat"
            anchors.fill: parent; anchors.margins: 22
            spacing: 12
            RowLayout {
                spacing: 8
                Label { text: (ri.row.title || "").toUpperCase(); color: t.dim; font.family: t.mono
                        font.pixelSize: 11; font.letterSpacing: 1.6; Layout.fillWidth: true }
                Label { text: ri.row.value || ""; color: t.text; font.family: t.mono; font.pixelSize: 34
                        font.weight: Font.Bold; font.letterSpacing: -1 }
                Label { text: ri.row.unit || ""; color: t.dim; font.family: t.mono; font.pixelSize: 13
                        Layout.alignment: Qt.AlignBottom; Layout.bottomMargin: 6 }
            }
            Meter { Layout.fillWidth: true; height: 14; value: ri.row.ratio || 0 }
            Label { text: ri.row.note || ""; color: t.faint; font.pixelSize: 12; elide: Text.ElideRight
                    Layout.fillWidth: true }
        }

        // ---- notice: page not moved yet
        ColumnLayout {
            visible: ri.type === "notice"
            anchors.centerIn: parent
            width: parent.width - 80
            spacing: 10
            Label { text: ri.row.title || ""; color: t.text; font.pixelSize: 16; font.weight: Font.Bold
                    Layout.alignment: Qt.AlignHCenter }
            Label { text: ri.row.subtitle || ""; color: t.dim; font.pixelSize: 13; wrapMode: Text.WordWrap
                    horizontalAlignment: Text.AlignHCenter; Layout.fillWidth: true }
            Btn { text: ri.row.label || ""; primary: true; Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 6
                  onClicked: hs.act(win.current, ri.row.id, "") }
        }

        // ---- standard rows
        RowLayout {
            visible: ri.type !== "stat" && ri.type !== "notice"
            anchors.fill: parent
            anchors.leftMargin: 20; anchors.rightMargin: 16
            spacing: 14

            Rectangle {   // app icon tile
                visible: ri.type === "process"
                width: 42; height: 42; radius: 12
                color: t.raised2; border.width: 1; border.color: t.line2
                Image { anchors.centerIn: parent; source: ri.row.icon ? icon(ri.row.icon) : ""
                        sourceSize: Qt.size(26, 26); asynchronous: true }
            }
            ColumnLayout {
                id: textCol
                Layout.fillWidth: true
                spacing: 3
                Label { text: ri.row.title || ""; color: t.text; font.pixelSize: 14
                        font.weight: ri.type === "process" ? Font.Bold : Font.Medium
                        elide: Text.ElideRight; Layout.fillWidth: true }
                Label { visible: !!ri.row.subtitle; text: ri.row.subtitle || ""; color: t.dim; font.pixelSize: 12
                        elide: Text.ElideRight
                        wrapMode: ri.type === "process" ? Text.NoWrap : Text.WordWrap
                        maximumLineCount: ri.type === "process" ? 1 : 3
                        Layout.fillWidth: true }
                Row {
                    visible: ri.type === "process"
                    spacing: 6; topPadding: 2
                    Repeater {
                        model: ri.row.pills || []
                        Tag { required property var modelData; text: modelData; tint: t.accent }
                    }
                    Tag { text: "PID " + (ri.row.pid || ""); tint: t.dim }
                }
            }

            Label { visible: ri.type === "info" && !!ri.row.value; text: ri.row.value || ""; color: t.dim
                    font.family: t.mono; font.pixelSize: 12 }
            Toggle {
                visible: ri.type === "switch"
                checked: !!ri.row.value
                onToggled: hs.act(win.current, ri.row.id, checked)
            }
            ColumnLayout {   // process memory
                visible: ri.type === "process"
                spacing: 7
                Layout.preferredWidth: 104; Layout.maximumWidth: 104
                Label { text: ri.row.mem || ""; color: t.text; font.family: t.mono; font.pixelSize: 13
                        font.weight: Font.Bold; Layout.alignment: Qt.AlignRight }
                Meter { Layout.fillWidth: true; height: 6; segments: 14; value: ri.row.ratio || 0 }
            }
            Item {
                visible: ri.type === "process"
                Layout.preferredWidth: 76; Layout.preferredHeight: 34
                Tag { visible: !!ri.row.self; text: "THIS APP"; tint: t.dim
                      anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter }
                Row {
                    visible: !ri.row.self
                    anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                    spacing: 8
                    IconBtn { glyph: "✕"; tip: "Close: asks it to quit"
                              onClicked: hs.act(win.current, ri.row.id, "close") }
                    IconBtn { glyph: "⏻"; danger: true; tip: "Force quit: stops it now, unsaved work is lost"
                              onClicked: confirm.ask(ri.row) }
                }
            }
            Btn { visible: ri.type === "button"; text: ri.row.label || ""; primary: ri.row.style === "primary"
                  danger: ri.row.style === "danger"; onClicked: hs.act(win.current, ri.row.id, "") }
        }
    }

    component Tag: Rectangle {
        property alias text: tl.text
        property color tint: t.accent
        height: 20; radius: 6; width: tl.implicitWidth + 14
        color: Qt.alpha(tint, 0.12); border.width: 1; border.color: Qt.alpha(tint, 0.22)
        Label { id: tl; anchors.centerIn: parent; color: tint; font.family: t.mono; font.pixelSize: 10
                font.letterSpacing: 0.4 }
    }

    // segmented level meter: filled blocks in the accent, the rest faint
    component Meter: Item {
        id: mt
        property real value: 0
        property int segments: 48
        readonly property int lit: Math.round(Math.max(0, Math.min(1, value)) * segments)
        Row {
            anchors.fill: parent
            spacing: 2
            Repeater {
                model: mt.segments
                Rectangle {
                    required property int index
                    width: (mt.width - (mt.segments - 1) * 2) / mt.segments
                    height: mt.height; radius: 1.5
                    color: index < mt.lit ? Qt.lighter(t.accent, 0.85 + 0.35 * index / mt.segments)
                                          : Qt.alpha(t.text, 0.07)
                }
            }
        }
    }

    component Toggle: Item {
        id: tg
        property bool checked: false
        signal toggled()
        width: 46; height: 26
        Rectangle {
            anchors.fill: parent; radius: 13
            color: tg.checked ? t.accent : t.raised2
            border.width: 1; border.color: tg.checked ? Qt.lighter(t.accent, 1.2) : t.line
            Behavior on color { ColorAnimation { duration: 160 } }
            Rectangle {
                width: 20; height: 20; radius: 10; y: 3
                x: tg.checked ? parent.width - width - 3 : 3
                color: tg.checked ? t.accentText : t.dim
                Behavior on x { NumberAnimation { duration: 180; easing.type: Easing.OutBack; easing.overshoot: 1.4 } }
                Behavior on color { ColorAnimation { duration: 160 } }
            }
        }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                    onClicked: { tg.checked = !tg.checked; tg.toggled() } }
    }

    component Btn: Rectangle {
        id: bt
        property alias text: bl.text
        property bool primary: false
        property bool danger: false
        signal clicked()
        height: 36; radius: 10; width: bl.implicitWidth + 34
        color: primary ? (bma.pressed ? Qt.darker(t.accent, 1.1) : bma.containsMouse ? Qt.lighter(t.accent, 1.1) : t.accent)
             : danger ? Qt.alpha(t.danger, bma.containsMouse ? 0.26 : 0.16)
             : (bma.containsMouse ? t.hover : t.raised2)
        border.width: 1
        border.color: primary ? Qt.lighter(t.accent, 1.25) : danger ? Qt.alpha(t.danger, 0.4) : t.line
        Behavior on color { ColorAnimation { duration: 120 } }
        Label { id: bl; anchors.centerIn: parent; font.pixelSize: 13; font.weight: Font.Bold
                color: bt.primary ? t.accentText : bt.danger ? t.danger : t.text }
        MouseArea { id: bma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: bt.clicked() }
    }

    component IconBtn: Rectangle {
        id: ib
        property string glyph: ""
        property string tip: ""
        property bool danger: false
        signal clicked()
        width: 34; height: 34; radius: 10
        color: danger ? Qt.alpha(t.danger, ibm.containsMouse ? 0.30 : 0.12) : (ibm.containsMouse ? t.hover : t.raised2)
        border.width: 1; border.color: danger ? Qt.alpha(t.danger, 0.35) : t.line
        Behavior on color { ColorAnimation { duration: 120 } }
        Label { anchors.centerIn: parent; text: ib.glyph; color: ib.danger ? t.danger : t.text
                font.pixelSize: 13; font.weight: Font.Bold }
        MouseArea { id: ibm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: ib.clicked() }
        ToolTip.visible: ibm.containsMouse && tip !== ""
        ToolTip.text: tip
        ToolTip.delay: 450
    }

    // ================================================================ force-quit confirmation
    Popup {
        id: confirm
        property var row: ({})
        function ask(r) { row = r; open() }
        anchors.centerIn: parent
        modal: true
        width: 400; padding: 26
        background: Rectangle { radius: 18; color: t.raised; border.color: t.line }
        Overlay.modal: Rectangle { color: Qt.alpha("#000000", 0.55) }
        enter: Transition {
            NumberAnimation { property: "scale"; from: 0.94; to: 1; duration: 160; easing.type: Easing.OutCubic }
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 140 }
        }
        ColumnLayout {
            anchors.fill: parent; spacing: 10
            Label { text: "Force quit " + (confirm.row.title || "") + "?"; color: t.text; font.pixelSize: 18
                    font.weight: Font.Black; wrapMode: Text.WordWrap; Layout.fillWidth: true }
            Label { text: "It stops at once. Anything unsaved in it is lost."; color: t.dim; font.pixelSize: 13
                    wrapMode: Text.WordWrap; Layout.fillWidth: true }
            RowLayout {
                Layout.topMargin: 12; Layout.alignment: Qt.AlignRight; spacing: 8
                Btn { text: "Cancel"; onClicked: confirm.close() }
                Btn { text: "Force quit"; danger: true
                      onClicked: { hs.act(win.current, confirm.row.id, "force"); confirm.close() } }
            }
        }
    }
}
