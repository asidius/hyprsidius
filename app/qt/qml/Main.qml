import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Shapes

ApplicationWindow {
    id: win
    width: 1180; height: 800
    minimumWidth: 880; minimumHeight: 560
    visible: true
    title: "Hyprsidius · " + hs.osLabel
    color: Qt.rgba(0.004, 0.027, 0.031, hs.glass)

    // ================================================================ design tokens
    QtObject {
        id: t
        readonly property real glass: hs.glass
        readonly property color bg: "#010708"
        readonly property color panel: Qt.rgba(0.012, 0.047, 0.051, Math.min(1, glass + 0.25))
        readonly property color raised: Qt.rgba(0.024, 0.071, 0.078, Math.min(1, glass + 0.35))
        readonly property color raised2: "#0b191b"
        readonly property color field: "#020b0c"
        readonly property color hover: "#12272a"
        readonly property color line: "#1f8fe0e4"
        readonly property color line2: "#108fe0e4"
        readonly property color text: "#e6f5f5"
        readonly property color dim: "#7f999c"
        readonly property color faint: "#4f6c6f"
        readonly property color accent: hs.theme.accent
        readonly property color accentText: hs.theme.accentText
        readonly property color danger: "#ff7d88"
        readonly property color warn: "#efc27a"
        readonly property string ui: hs.uiFont
        readonly property string mono: hs.monoFont
    }
    palette.window: t.bg
    palette.windowText: t.text
    palette.text: t.text
    palette.base: t.field
    palette.button: t.raised2
    palette.buttonText: t.text
    palette.highlight: t.accent
    palette.highlightedText: t.accentText
    palette.toolTipBase: t.raised2
    palette.toolTipText: t.text
    font.family: t.ui
    font.pixelSize: 14

    property string current: ""
    property var currentNav: hs.nav.find(n => n.key === current) || ({})
    property string flashRow: ""
    property double lastWheel: 0   // live pages wait while you scroll, so a refresh never interrupts it

    function icon(name, col) { return name ? "image://icon/" + name + (col ? "?" + col : "") : "" }
    function act(id, value) { hs.act(current, id, value === undefined ? "" : value) }
    function go(key, row) {
        if (current !== key) {
            if (current) hs.left(current)
            current = key
            items.clear()
            list.positionViewAtBeginning()
        }
        flashRow = row || ""
        reload()
        if (row) jumpTimer.restart()
    }
    // Qt colours are #aarrggbb; Hyprsidius stores #rrggbbaa
    function qcol(h) { h = (h || "#000000").replace("#", ""); return h.length === 8 ? "#" + h.slice(6) + h.slice(0, 6) : "#" + h }
    function hcol(c, alpha) {
        const x = v => ("0" + Math.round(v * 255).toString(16)).slice(-2)
        return "#" + x(c.r) + x(c.g) + x(c.b) + (alpha ? x(c.a) : "")
    }

    // ---------------------------------------------------------------- page data
    // Rows are kept and updated in place (a refresh changes their contents, not the rows themselves),
    // so live pages and every control change redraw only what changed.
    ListModel { id: items }
    function reload() {
        if (!current) return
        const secs = hs.sections(current)
        const flat = []
        for (let si = 0; si < secs.length; si++) {
            const s = secs[si]
            const n = (s.rows || []).length
            if (s.title || s.desc || (s.actions || []).length)
                flat.push({ kind: "head", key: "h" + si + ":" + s.title, rid: "", json: JSON.stringify(s),
                            first: false, last: false })
            else if (si > 0)
                flat.push({ kind: "gap", key: "g" + si, rid: "", json: "{}", first: false, last: false })
            for (let i = 0; i < n; i++) {
                const r = s.rows[i]
                flat.push({ kind: "row", key: "r" + si + ":" + r.id, rid: r.id, json: JSON.stringify(r),
                            first: i === 0, last: i === n - 1 })
            }
        }
        let same = flat.length === items.count
        for (let i = 0; same && i < flat.length; i++) same = items.get(i).key === flat[i].key
        if (!same) {
            // keep rows that are still there; only add and remove the ones that changed
            let i = 0
            for (; i < flat.length; i++) {
                if (i < items.count && items.get(i).key === flat[i].key) {
                    const o = items.get(i)
                    if (o.json !== flat[i].json || o.first !== flat[i].first || o.last !== flat[i].last)
                        items.set(i, flat[i])
                    continue
                }
                let found = -1
                for (let j = i + 1; j < items.count && j < i + 40; j++)
                    if (items.get(j).key === flat[i].key) { found = j; break }
                if (found > 0) { items.remove(i, found - i); i--; continue }
                items.insert(i, flat[i])
            }
            if (items.count > flat.length) items.remove(flat.length, items.count - flat.length)
            return
        }
        for (let i = 0; i < flat.length; i++) {
            const old = items.get(i)
            if (old.json !== flat[i].json || old.first !== flat[i].first || old.last !== flat[i].last)
                items.set(i, flat[i])
        }
    }
    Component.onCompleted: {
        const start = hs.startPage && hs.nav.find(n => n.key === hs.startPage) ? hs.startPage
                      : hs.nav.length ? hs.nav[0].key : ""
        go(start)
    }
    onActiveChanged: if (active && current) { hs.takeJobs(); reload() }   // back from a terminal or another app

    Connections {
        target: hs
        function onToastSig(msg) { toast.show(msg) }
        function onPageDirty(key) { if (!key || key === win.current) win.reload() }
        function onAsk(q) { ask.show(q) }
        function onPickFile(p) { files.show(p) }
        function onGoPage(key) { win.go(key) }
        function onRaiseWindow() { win.show(); win.raise(); win.requestActivate() }
    }
    Shortcut { sequence: "Ctrl+F"; onActivated: search.forceActiveFocus() }
    Shortcut { sequence: "Ctrl+R"; onActivated: win.reload() }
    Shortcut { sequence: "Ctrl+Shift+D"; onActivated: diag.visible = !diag.visible }

    // ---- diagnostics: frames per second, what draws the window, what the last wheel turn reported
    property string wheelInfo: "no wheel yet"
    property int frames: 0
    onFrameSwapped: frames++
    Rectangle {
        id: diag
        visible: false
        z: 20
        anchors.top: parent.top; anchors.right: parent.right; anchors.margins: 16
        width: 420; height: dcol.implicitHeight + 20; radius: 12
        color: "#f0010506"; border.color: t.accent
        property int fps: 0
        property string mem: ""
        Timer { running: diag.visible; repeat: true; interval: 1000; triggeredOnStart: true
                onTriggered: { diag.fps = win.frames; win.frames = 0; diag.mem = hs.memInfo() } }
        Column {
            id: dcol; x: 12; y: 10; width: parent.width - 24; spacing: 4
            Label { text: "FPS " + diag.fps + "   (scroll to see it under load)"; color: t.text; font.family: t.mono; font.pixelSize: 12 }
            Label { text: hs.renderInfo; color: t.text; font.family: t.mono; font.pixelSize: 11; wrapMode: Text.WrapAnywhere; width: parent.width }
            Label { text: diag.mem; color: t.text; font.family: t.mono; font.pixelSize: 11
                    wrapMode: Text.WordWrap; width: parent.width }
            Label { text: "wheel " + win.wheelInfo; color: t.text; font.family: t.mono; font.pixelSize: 11; wrapMode: Text.WrapAnywhere; width: parent.width }
            Label { text: "screen " + Screen.width + "×" + Screen.height + " @" + Screen.devicePixelRatio + "x · refresh " + Math.round(Screen.refreshRate || 0) + " Hz"
                    color: t.dim; font.family: t.mono; font.pixelSize: 11 }
        }
    }
    Shortcut { sequence: "Escape"; onActivated: { if (search.text) search.text = "" } }

    // ================================================================ backdrop: an accent glow and a dot grid,
    // drawn by the GPU from a gradient and a tiny tiled picture (no full-window image kept in memory)
    Shape {
        anchors.fill: parent
        ShapePath {
            strokeWidth: 0; strokeColor: "transparent"
            fillGradient: RadialGradient {
                centerX: win.width * 0.72; centerY: -40; focalX: centerX; focalY: centerY
                centerRadius: Math.max(win.width, win.height) * 0.62; focalRadius: 0
                GradientStop { position: 0; color: Qt.alpha(t.accent, 0.13) }
                GradientStop { position: 0.45; color: Qt.alpha(t.accent, 0.04) }
                GradientStop { position: 1; color: Qt.alpha(t.accent, 0) }
            }
            startX: 0; startY: 0
            PathLine { x: win.width; y: 0 }
            PathLine { x: win.width; y: win.height }
            PathLine { x: 0; y: win.height }
            PathLine { x: 0; y: 0 }
        }
    }
    Image {
        anchors.left: parent.left; anchors.right: parent.right; y: 0
        height: 720
        source: "dots.png"
        fillMode: Image.TileHorizontally
        smooth: false
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: 10
        spacing: 10

        // ================================================================ sidebar (floating)
        Rectangle {
            Layout.fillHeight: true
            Layout.preferredWidth: 252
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
                        Label { text: "v" + hs.version; color: t.faint; font.family: t.mono; font.pixelSize: 10
                                font.letterSpacing: 0.6 }
                    }
                }

                Rectangle {   // search
                    Layout.fillWidth: true
                    height: 40; radius: 12
                    color: search.activeFocus ? t.raised2 : t.field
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
                        onTextChanged: searchTimer.restart()
                        Keys.onReturnPressed: if (results.count) results.itemAtIndex(0).open()
                        Keys.onDownPressed: results.forceActiveFocus()
                    }
                    Timer { id: searchTimer; interval: 90; onTriggered: results.model = hs.search(search.text) }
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
                    WheelScroll { view: navList }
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
                            Image { source: icon(nd.modelData.icon, nd.sel ? t.accent : t.dim); sourceSize: Qt.size(16, 16) }
                            Label {
                                Layout.fillWidth: true
                                text: nd.modelData.title
                                color: nd.sel ? t.text : Qt.alpha(t.text, 0.8)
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

                // ---- footer: updates and which setup's pages are shown
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    Rectangle { Layout.fillWidth: true; height: 1; color: t.line2; Layout.bottomMargin: 4 }
                    FootBtn {
                        Layout.fillWidth: true
                        glyph: "software-update-available-symbolic"
                        text: hs.updateLabel
                        hot: hs.updateReady
                        tip: hs.updateReady ? "Install the new version (your settings are kept)" : "Check for updates"
                        onClicked: hs.updateClicked()
                    }
                    FootBtn {
                        Layout.fillWidth: true
                        glyph: "computer-symbolic"
                        text: hs.osLabel
                        tip: "Which setup's pages to show. Click to switch"
                        onClicked: hs.pickSetup()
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
            cacheBuffer: 800
            boundsBehavior: Flickable.StopAtBounds
            readonly property real colW: Math.min(width - 72, 780)
            flickDeceleration: 4000
            maximumFlickVelocity: 6000
            reuseItems: true
            WheelScroll { view: list }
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
            footer: Item { width: 1; height: 64 }

            delegate: Item {
                id: d
                required property int index
                required property string kind
                required property string json
                required property bool first
                required property bool last
                readonly property var info: JSON.parse(json)
                width: list.width
                height: kind === "head" ? head.height : kind === "gap" ? 16 : rowItem.height

                // ---- section heading: SMALL CAPS ──────── actions
                Item {
                    id: head
                    visible: d.kind === "head"
                    x: list.colX; width: list.colW
                    height: d.kind === "head" ? headCol.implicitHeight + 38 : 0
                    Column {
                        id: headCol
                        anchors.bottom: parent.bottom; anchors.bottomMargin: 12
                        width: parent.width
                        spacing: 8
                        RowLayout {
                            width: parent.width; spacing: 12
                            Label { visible: !!d.info.title
                                    text: (d.info.title || "").split(" · ")[0].toUpperCase(); color: t.dim
                                    font.family: t.mono; font.pixelSize: 11; font.letterSpacing: 1.6
                                    Layout.maximumWidth: list.colW * 0.55; elide: Text.ElideRight }
                            Rectangle { Layout.fillWidth: true; height: 1; color: t.line2 }
                            Label { visible: (d.info.title || "").indexOf(" · ") > 0
                                    text: (d.info.title || "").split(" · ")[1] || ""
                                    color: t.accent; font.family: t.mono; font.pixelSize: 11 }
                            Repeater {
                                model: d.kind === "head" ? (d.info.actions || []) : []
                                ActBtn { required property var modelData; a: modelData }
                            }
                        }
                        Label { visible: !!d.info.desc; text: d.info.desc || ""; color: t.dim; font.pixelSize: 13
                                width: parent.width; wrapMode: Text.WordWrap; lineHeight: 1.1 }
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

    Timer {   // pages that change by themselves refresh while shown and the window is active
        interval: Math.max(1, hs.live(win.current)) * 1000
        running: !!win.current && hs.live(win.current) > 0 && win.active && win.visibility !== Window.Minimized
                 && !ask.opened && !files.busy && !list.moving
        repeat: true
        onTriggered: if (Date.now() - win.lastWheel > 1500) win.reload()
    }
    Timer {
        id: jumpTimer; interval: 80
        onTriggered: {
            for (let i = 0; i < items.count; i++) {
                if (items.get(i).kind === "row" && items.get(i).rid === win.flashRow) {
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
        function show(m) { msg = m; opacity = 1; hideTimer.interval = Math.max(3200, m.length * 55); hideTimer.restart() }
        x: 262 + (win.width - 272 - width) / 2
        anchors.bottom: parent.bottom; anchors.bottomMargin: 30
        width: Math.min(toastRow.implicitWidth + 36, win.width - 320); height: toastRow.implicitHeight + 22; radius: 14
        color: t.raised2; border.color: t.line
        opacity: 0; visible: opacity > 0
        z: 10
        Behavior on opacity { NumberAnimation { duration: 180 } }
        RowLayout {
            id: toastRow
            anchors.centerIn: parent; spacing: 10
            width: Math.min(implicitWidth, win.width - 356)
            Rectangle { width: 7; height: 7; radius: 4; color: t.accent }
            Label { text: toast.msg; color: t.text; font.pixelSize: 13; wrapMode: Text.WordWrap
                    Layout.maximumWidth: win.width - 380 }
        }
        MouseArea { anchors.fill: parent; onClicked: toast.opacity = 0 }
        Timer { id: hideTimer; interval: 3200; onTriggered: toast.opacity = 0 }
    }

    // ================================================================ row
    component RowItem: Item {
        id: ri
        property var row: ({})
        property bool first: false
        property bool last: false
        function flash() { flashAnim.restart() }
        readonly property string type: row.type || ""
        readonly property bool on: row.enabled !== false
        readonly property int indent: (row.indent || 0) * 26
        readonly property bool clickable: on && (row.nav || type === "expander" || type === "check" || type === "option")
        implicitHeight: body.item ? body.item.implicitHeight : 60
        height: implicitHeight

        function click() {
            if (!clickable) return
            if (type === "check" || type === "expander") act(row.id, !row.value)
            else act(row.id, "")
        }

        // one rounded panel per section: each row draws its slice of it. No clipping: clipped items
        // can't be batched by the renderer, which is what made long pages heavy to scroll.
        Rectangle {   // rounded ends (first and last rows) carry the border
            visible: ri.first || ri.last
            anchors.fill: parent
            radius: 16
            color: t.raised
            border.width: 1; border.color: t.line2
        }
        Rectangle {   // squares off the side that joins the next or previous row
            visible: !(ri.first && ri.last)
            x: 0; width: parent.width
            y: ri.first ? parent.height / 2 : 0
            height: ri.first || ri.last ? parent.height / 2 : parent.height
            color: t.raised
            Rectangle { width: 1; height: parent.height; color: t.line2 }
            Rectangle { x: parent.width - 1; width: 1; height: parent.height; color: t.line2 }
        }
        Rectangle {   // hover and search flash
            id: hl
            anchors.fill: parent; anchors.margins: 1
            anchors.topMargin: ri.first ? 1 : 0; anchors.bottomMargin: ri.last ? 1 : 0
            radius: ri.first || ri.last ? 15 : 0
            color: ha.containsMouse && ri.clickable ? Qt.alpha(t.text, 0.03) : "transparent"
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
        Rectangle {   // accent edge on hover, and a warm one for warnings
            visible: (ha.containsMouse && ri.clickable) || ri.row.tone === "warn"
            x: 1; width: 2; height: parent.height - 24; anchors.verticalCenter: parent.verticalCenter
            radius: 1; color: ri.row.tone === "warn" ? t.warn : t.accent
        }
        Rectangle {   // nesting guide for rows inside an expander
            visible: ri.indent > 0
            x: 24; width: 1; height: parent.height; color: t.line
        }
        MouseArea {
            id: ha; anchors.fill: parent; hoverEnabled: true
            cursorShape: ri.clickable ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: ri.click()
        }
        Rectangle { visible: !ri.last; height: 1; color: t.line2
                    anchors.bottom: parent.bottom; anchors.left: parent.left; anchors.right: parent.right
                    anchors.leftMargin: 20 + ri.indent; anchors.rightMargin: 20 }

        Loader {
            id: body
            x: ri.indent; width: parent.width - ri.indent
            sourceComponent: ri.type === "stat" ? statC : ri.type === "buttons" ? barC : ri.type === "mono" ? monoC
                           : ri.type === "image" ? imageC : ri.type === "option" ? optionC
                           : ri.type === "monitors" ? monC : ri.type === "process" ? procC : lineC
        }

        // ---- the usual row: [lead] title/subtitle [control] [actions]
        Component {
            id: lineC
            Item {
                implicitHeight: Math.max(62, rl.implicitHeight + 26)
                RowLayout {
                    id: rl
                    anchors.left: parent.left; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                    anchors.leftMargin: 20; anchors.rightMargin: 16
                    spacing: 14
                    opacity: ri.on ? 1 : 0.45

                    CheckBox2 { visible: ri.type === "check"; checked: !!ri.row.value; onClicked: ri.click() }
                    Image {
                        visible: ri.type === "expander"
                        source: icon("go-next-symbolic", t.dim); sourceSize: Qt.size(14, 14)
                        rotation: ri.row.value ? 90 : 0
                        Behavior on rotation { NumberAnimation { duration: 140 } }
                    }
                    Rectangle {   // icon tile
                        visible: !!ri.row.icon && ri.type !== "expander"
                        width: 34; height: 34; radius: 10
                        color: ri.row.tone === "warn" ? Qt.alpha(t.warn, 0.12) : t.raised2
                        border.width: 1; border.color: ri.row.tone === "warn" ? Qt.alpha(t.warn, 0.3) : t.line2
                        Image { anchors.centerIn: parent; asynchronous: true
                                source: icon(ri.row.icon, ri.row.tone === "warn" ? t.warn
                                                          : ri.row.tone === "note" ? t.accent : t.dim)
                                sourceSize: Qt.size(20, 20) }
                    }
                    ColumnLayout {
                        id: textCol
                        Layout.fillWidth: true
                        spacing: 3
                        RowLayout {
                            spacing: 8; Layout.fillWidth: true
                            Label { text: ri.row.title || ""; color: t.text; font.pixelSize: 14; font.weight: Font.Medium
                                    font.family: ri.row.mono && ri.type === "info" ? t.mono : t.ui
                                    elide: Text.ElideRight; Layout.fillWidth: !ri.row.badge }
                            Tag { visible: !!ri.row.badge; text: (ri.row.badge || "").toUpperCase(); tint: t.accent }
                            Item { visible: !!ri.row.badge; Layout.fillWidth: true }
                        }
                        Label { visible: !!ri.row.subtitle; text: ri.row.subtitle || ""; color: t.dim; font.pixelSize: 12
                                wrapMode: Text.WordWrap; maximumLineCount: 6; elide: Text.ElideRight
                                textFormat: Text.PlainText; Layout.fillWidth: true; lineHeight: 1.08 }
                        Rectangle {   // long values (commands, launch options) under the text, as code
                            visible: ri.type === "info" && !!ri.row.value && String(ri.row.value).length > 22
                            Layout.fillWidth: true; Layout.topMargin: 4
                            implicitHeight: lv.implicitHeight + 14; radius: 8
                            color: t.field; border.width: 1; border.color: t.line2
                            Label { id: lv; x: 10; y: 7; width: parent.width - 20; text: ri.row.value || ""
                                    color: t.text; font.family: t.mono; font.pixelSize: 12; wrapMode: Text.WrapAnywhere }
                        }
                    }
                    Label { visible: ri.type === "info" && !!ri.row.value && String(ri.row.value).length <= 22
                            text: ri.row.value || ""; color: t.dim; font.family: t.mono; font.pixelSize: 12 }
                    Spinner { visible: !!ri.row.busy }
                    Loader {
                        id: ctl
                        enabled: ri.on
                        sourceComponent: ri.type === "switch" ? switchC : ri.type === "spin" ? spinC
                                       : ri.type === "choice" ? choiceC : ri.type === "entry" ? entryC
                                       : ri.type === "colour" ? colourC : ri.type === "button" ? buttonC
                                       : ri.type === "swatches" ? swatchC : null
                    }
                    Repeater {
                        model: ri.row.actions || []
                        ActBtn { required property var modelData; a: modelData }
                    }
                    Image { visible: !!ri.row.nav; source: icon("go-next-symbolic", t.faint); sourceSize: Qt.size(14, 14) }
                }
            }
        }
        Component { id: switchC
            Toggle { checked: !!ri.row.value; onToggled: v => act(ri.row.id, v) } }
        Component { id: buttonC
            Btn { text: ri.row.label || ""; primary: ri.row.style === "primary"; danger: ri.row.style === "danger"
                  onClicked: act(ri.row.id, "") } }
        Component { id: spinC
            Stepper { row: ri.row } }
        Component { id: choiceC
            Dropdown { row: ri.row } }
        Component { id: entryC
            Entry { row: ri.row } }
        Component { id: colourC
            Swatch { row: ri.row } }
        Component { id: swatchC
            Row {
                spacing: 6
                Repeater {
                    model: ri.row.value || []
                    Rectangle { required property var modelData; width: 26; height: 26; radius: 8
                                color: qcol(modelData); border.width: 1; border.color: t.line }
                }
            } }

        // ---- stat: big monospaced figure over a segmented meter
        Component {
            id: statC
            Item {
                implicitHeight: 128
                ColumnLayout {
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
            }
        }

        // ---- a bar of buttons, right-aligned
        Component {
            id: barC
            Item {
                implicitHeight: 60
                Row {
                    anchors.right: parent.right; anchors.rightMargin: 16; anchors.verticalCenter: parent.verticalCenter
                    spacing: 8
                    Repeater {
                        model: ri.row.items || []
                        Btn { required property var modelData
                              text: modelData.label; primary: modelData.style === "primary"
                              danger: modelData.style === "danger"; enabled: modelData.enabled !== false
                              onClicked: act(modelData.id, "") }
                    }
                }
            }
        }

        // ---- code / ASCII preview
        Component {
            id: monoC
            Item {
                implicitHeight: Math.min(ri.row.height || 300, mt.implicitHeight + 20) + 24
                Rectangle {
                    anchors.fill: parent; anchors.margins: 12; anchors.leftMargin: 20; anchors.rightMargin: 20
                    radius: 10; color: t.field; border.width: 1; border.color: t.line2
                    Flickable {
                        anchors.fill: parent; anchors.margins: 10
                        contentWidth: mt.implicitWidth; contentHeight: mt.implicitHeight
                        clip: true; boundsBehavior: Flickable.StopAtBounds
                        interactive: contentHeight > height || contentWidth > width
                        Text { id: mt; text: ri.row.value || ""; color: t.text; font.family: t.mono; font.pixelSize: 12
                               textFormat: ri.row.rich ? Text.RichText : Text.PlainText }
                    }
                }
            }
        }

        // ---- picture
        Component {
            id: imageC
            Item {
                implicitHeight: (ri.row.height || 180) + 24
                Rectangle {
                    anchors.fill: parent; anchors.margins: 12; anchors.leftMargin: 20; anchors.rightMargin: 20
                    radius: 12; color: t.field; clip: true
                    Image { anchors.fill: parent; anchors.margins: 6; fillMode: Image.PreserveAspectFit
                            asynchronous: true; cache: false
                            source: ri.row.value ? "file://" + ri.row.value : ""
                            sourceSize.height: (ri.row.height || 180) * 2 }
                }
            }
        }

        // ---- one choice of several, with a rich preview (Starship styles)
        Component {
            id: optionC
            Item {
                implicitHeight: oc.implicitHeight + 26
                ColumnLayout {
                    id: oc
                    x: 20; y: 13; width: parent.width - 40
                    spacing: 8
                    RowLayout {
                        spacing: 12
                        Rectangle {
                            width: 18; height: 18; radius: 9
                            color: "transparent"; border.width: 2; border.color: ri.row.value ? t.accent : t.faint
                            Rectangle { anchors.centerIn: parent; width: 8; height: 8; radius: 4; color: t.accent
                                        visible: !!ri.row.value }
                        }
                        Label { text: ri.row.title || ""; color: t.text; font.pixelSize: 14; font.weight: Font.Bold
                                Layout.fillWidth: true }
                        Label { visible: !!ri.row.note; text: ri.row.note || ""; color: t.faint; font.pixelSize: 12 }
                    }
                    Rectangle {
                        Layout.fillWidth: true; Layout.leftMargin: 30
                        implicitHeight: pv.implicitHeight + 16; radius: 8
                        color: "#010809"; border.width: 1; border.color: ri.row.value ? Qt.alpha(t.accent, 0.35) : t.line2
                        Text { id: pv; x: 10; y: 8; width: parent.width - 20; text: ri.row.preview || ""
                               textFormat: Text.RichText; color: t.text; font.family: t.mono; font.pixelSize: 12
                               clip: true }
                    }
                }
            }
        }

        // ---- monitors: drag the screens into place
        Component {
            id: monC
            Item {
                id: mc
                implicitHeight: 280
                readonly property var mons: ri.row.mons || []
                readonly property real minX: Math.min(...mons.map(m => m.x), 0)
                readonly property real minY: Math.min(...mons.map(m => m.y), 0)
                readonly property real maxX: Math.max(...mons.map(m => m.x + m.w), 1)
                readonly property real maxY: Math.max(...mons.map(m => m.y + m.h), 1)
                readonly property real sc: Math.min((width - 80) / (maxX - minX), (height - 60) / (maxY - minY))
                readonly property real ox: (width - (maxX - minX) * sc) / 2
                readonly property real oy: (height - (maxY - minY) * sc) / 2
                Rectangle {
                    anchors.fill: parent; anchors.margins: 12; anchors.leftMargin: 20; anchors.rightMargin: 20
                    radius: 12; color: t.field; border.width: 1; border.color: t.line2
                }
                Repeater {
                    model: mc.mons
                    Rectangle {
                        id: mr
                        required property var modelData
                        readonly property bool prim: modelData.name === ri.row.primary
                        x: mc.ox + (modelData.x - mc.minX) * mc.sc
                        y: mc.oy + (modelData.y - mc.minY) * mc.sc
                        width: modelData.w * mc.sc; height: modelData.h * mc.sc
                        radius: 8
                        color: drag.active ? Qt.alpha(t.accent, 0.28) : Qt.alpha(t.accent, prim ? 0.2 : 0.1)
                        border.width: prim ? 2 : 1; border.color: prim ? t.accent : Qt.alpha(t.accent, 0.5)
                        Column {
                            anchors.centerIn: parent; spacing: 2
                            Label { text: mr.modelData.name; color: t.text; font.weight: Font.Bold; font.pixelSize: 13
                                    anchors.horizontalCenter: parent.horizontalCenter }
                            Label { text: mr.modelData.label + (mr.prim ? "  ·  primary" : ""); color: t.dim
                                    font.family: t.mono; font.pixelSize: 10; anchors.horizontalCenter: parent.horizontalCenter }
                        }
                        DragHandler {
                            id: drag
                            onActiveChanged: if (!active) act("canvas", {
                                name: mr.modelData.name,
                                x: Math.round((mr.x - mc.ox) / mc.sc + mc.minX),
                                y: Math.round((mr.y - mc.oy) / mc.sc + mc.minY) })
                        }
                        HoverHandler { cursorShape: Qt.SizeAllCursor }
                    }
                }
            }
        }

        // ---- running program
        Component {
            id: procC
            Item {
                implicitHeight: 76
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 20; anchors.rightMargin: 16
                    spacing: 14
                    Rectangle {
                        width: 42; height: 42; radius: 12
                        color: t.raised2; border.width: 1; border.color: t.line2
                        Image { anchors.centerIn: parent; source: icon(ri.row.icon); sourceSize: Qt.size(26, 26)
                                asynchronous: true }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 3
                        Label { text: ri.row.title || ""; color: t.text; font.pixelSize: 14; font.weight: Font.Bold
                                elide: Text.ElideRight; Layout.fillWidth: true }
                        Label { text: ri.row.subtitle || ""; color: t.dim; font.pixelSize: 12; elide: Text.ElideRight
                                Layout.fillWidth: true }
                        Row {
                            spacing: 6; topPadding: 2
                            Repeater {
                                model: ri.row.pills || []
                                Tag { required property var modelData; text: modelData; tint: t.accent }
                            }
                            Tag { text: "PID " + (ri.row.pid || ""); tint: t.dim }
                        }
                    }
                    ColumnLayout {
                        spacing: 7
                        Layout.preferredWidth: 104; Layout.maximumWidth: 104
                        Label { text: ri.row.mem || ""; color: t.text; font.family: t.mono; font.pixelSize: 13
                                font.weight: Font.Bold; Layout.alignment: Qt.AlignRight }
                        Meter { Layout.fillWidth: true; height: 6; segments: 14; value: ri.row.ratio || 0 }
                    }
                    Item {
                        Layout.preferredWidth: 80; Layout.preferredHeight: 34
                        Tag { visible: !!ri.row.self; text: "THIS APP"; tint: t.dim
                              anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter }
                        Row {
                            visible: !ri.row.self
                            anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                            spacing: 8
                            IconBtn { glyph: "✕"; tip: "Close: asks it to quit"; onClicked: act(ri.row.id, "close") }
                            IconBtn { glyph: "⏻"; danger: true; tip: "Force quit: stops it now, unsaved work is lost"
                                      onClicked: ask.show({ page: win.current, id: ri.row.id, value: "force",
                                                            title: "Force quit " + ri.row.title + "?",
                                                            body: "It stops at once. Anything unsaved in it is lost.",
                                                            ok: "Force quit", danger: true }) }
                        }
                    }
                }
            }
        }
    }

    // ================================================================ controls
    // Mouse wheel: about three lines per notch with a short glide; touchpads scroll one to one.
    // On Wayland a mouse wheel also reports a tiny pixel distance (about 15 px a notch): going by that
    // made scrolling crawl, so a mouse always goes by its notches.
    component WheelScroll: WheelHandler {
        id: wh
        property Flickable view
        target: null
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
        function clamp(y) { return Math.max(view.originY, Math.min(view.originY + view.contentHeight - view.height, y)) }
        onWheel: ev => {
            win.lastWheel = Date.now()
            win.wheelInfo = "angle " + ev.angleDelta.y + " · pixel " + ev.pixelDelta.y + " · device " +
                            (ev.device ? ev.device.type + " " + ev.device.name : "?") + " · phase " + ev.phase + " · at " + Math.round(view.contentY)
            if (view.contentHeight <= view.height) return
            // Qt on Hyprland labels a plain mouse as a touchpad, so go by how the event behaves: a
            // touchpad scroll comes in phases (begin, update, end); a wheel notch has none
            const pad = ev.phase !== Qt.NoScrollPhase
            if (pad && ev.pixelDelta.y !== 0) {   // touchpad
                glide.stop()
                view.contentY = wh.clamp(view.contentY - ev.pixelDelta.y)
                return
            }
            const from = glide.running ? glide.to : view.contentY
            glide.stop()
            const notches = ev.angleDelta.y !== 0 ? ev.angleDelta.y / 120 : ev.pixelDelta.y / 15
            glide.to = wh.clamp(from - notches * 160)
            glide.start()
        }
        property NumberAnimation glide: NumberAnimation {
            target: wh.view; property: "contentY"; duration: 160; easing.type: Easing.OutCubic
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

    component Spinner: Item {
        width: 18; height: 18
        Rectangle {
            anchors.fill: parent; radius: 9; color: "transparent"
            border.width: 2; border.color: Qt.alpha(t.accent, 0.25)
        }
        Rectangle {
            width: 6; height: 6; radius: 3; color: t.accent; x: 6; y: -1
            transformOrigin: Item.Center
        }
        RotationAnimation on rotation { running: parent.visible; from: 0; to: 360; duration: 900; loops: Animation.Infinite }
    }

    component Toggle: Item {
        id: tg
        property bool checked: false
        signal toggled(bool value)
        implicitWidth: 46; implicitHeight: 26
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
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; enabled: tg.enabled
                    onClicked: tg.toggled(!tg.checked) }
    }

    component CheckBox2: Rectangle {
        id: cb
        property bool checked: false
        signal clicked()
        width: 20; height: 20; radius: 6
        color: checked ? t.accent : "transparent"
        border.width: checked ? 0 : 2; border.color: t.faint
        Behavior on color { ColorAnimation { duration: 120 } }
        Image { anchors.centerIn: parent; visible: cb.checked; source: icon("object-select-symbolic", t.accentText)
                sourceSize: Qt.size(14, 14) }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: cb.clicked() }
    }

    component Btn: Rectangle {
        id: bt
        property alias text: bl.text
        property bool primary: false
        property bool danger: false
        property bool small: false
        signal clicked()
        implicitHeight: small ? 30 : 36; implicitWidth: bl.implicitWidth + (small ? 24 : 34)
        radius: small ? 8 : 10
        opacity: enabled ? 1 : 0.4
        color: primary ? (bma.pressed ? Qt.darker(t.accent, 1.1) : bma.containsMouse ? Qt.lighter(t.accent, 1.1) : t.accent)
             : danger ? Qt.alpha(t.danger, bma.containsMouse ? 0.26 : 0.14)
             : (bma.containsMouse ? t.hover : t.raised2)
        border.width: 1
        border.color: primary ? Qt.lighter(t.accent, 1.25) : danger ? Qt.alpha(t.danger, 0.4) : t.line
        Behavior on color { ColorAnimation { duration: 120 } }
        Label { id: bl; anchors.centerIn: parent; font.pixelSize: bt.small ? 12 : 13; font.weight: Font.Bold
                color: bt.primary ? t.accentText : bt.danger ? t.danger : t.text }
        MouseArea { id: bma; anchors.fill: parent; hoverEnabled: true; enabled: bt.enabled
                    cursorShape: Qt.PointingHandCursor; onClicked: bt.clicked() }
    }

    component IconBtn: Rectangle {
        id: ib
        property string glyph: ""
        property string img: ""
        property string tip: ""
        property bool danger: false
        property bool small: false
        signal clicked()
        implicitWidth: small ? 30 : 34; implicitHeight: implicitWidth; radius: small ? 8 : 10
        opacity: enabled ? 1 : 0.4
        color: danger ? Qt.alpha(t.danger, ibm.containsMouse ? 0.30 : 0.12) : (ibm.containsMouse ? t.hover : t.raised2)
        border.width: 1; border.color: danger ? Qt.alpha(t.danger, 0.35) : t.line
        Behavior on color { ColorAnimation { duration: 120 } }
        Label { anchors.centerIn: parent; visible: !ib.img; text: ib.glyph; color: ib.danger ? t.danger : t.text
                font.pixelSize: 13; font.weight: Font.Bold }
        Image { anchors.centerIn: parent; visible: !!ib.img; source: icon(ib.img, ib.danger ? t.danger : t.text)
                sourceSize: Qt.size(15, 15) }
        MouseArea { id: ibm; anchors.fill: parent; hoverEnabled: true; enabled: ib.enabled
                    cursorShape: Qt.PointingHandCursor; onClicked: ib.clicked() }
        ToolTip.visible: ibm.containsMouse && tip !== ""
        ToolTip.text: tip
        ToolTip.delay: 450
    }

    // a row or section action: {id, label, icon, style, tip, enabled}
    component ActBtn: Item {
        id: ab
        property var a: ({})
        implicitWidth: a.label ? b1.implicitWidth : b2.implicitWidth
        implicitHeight: a.label ? b1.implicitHeight : b2.implicitHeight
        Btn { id: b1; visible: !!ab.a.label; small: true; text: ab.a.label || ""; enabled: ab.a.enabled !== false
              primary: ab.a.style === "primary"; danger: ab.a.style === "danger"; onClicked: act(ab.a.id, "") }
        IconBtn { id: b2; visible: !ab.a.label; small: true; img: ab.a.icon || ""; tip: ab.a.tip || ""
                  danger: ab.a.style === "danger"; enabled: ab.a.enabled !== false; onClicked: act(ab.a.id, "") }
    }

    component FootBtn: Rectangle {
        id: fb
        property string glyph: ""
        property alias text: fl.text
        property string tip: ""
        property bool hot: false
        signal clicked()
        implicitHeight: 36; radius: 10
        color: hot ? Qt.alpha(t.accent, fma.containsMouse ? 0.3 : 0.18) : fma.containsMouse ? Qt.alpha(t.text, 0.05) : "transparent"
        border.width: hot ? 1 : 0; border.color: Qt.alpha(t.accent, 0.5)
        RowLayout {
            anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12; spacing: 10
            Image { source: icon(fb.glyph, fb.hot ? t.accent : t.faint); sourceSize: Qt.size(14, 14) }
            Label { id: fl; color: fb.hot ? t.text : t.dim; font.pixelSize: 12; elide: Text.ElideRight
                    Layout.fillWidth: true; font.weight: fb.hot ? Font.Bold : Font.Normal }
        }
        MouseArea { id: fma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: fb.clicked() }
        ToolTip.visible: fma.containsMouse && tip !== ""
        ToolTip.text: tip
        ToolTip.delay: 600
    }

    // number with − and + and a field to type in
    component Stepper: Rectangle {
        id: st
        property var row: ({})
        readonly property real val: Number(row.value || 0)
        readonly property int digits: row.digits || 0
        function send(v) {
            v = Math.max(row.min, Math.min(row.max, v))
            v = Number(v.toFixed(digits))
            if (v !== val) act(row.id, v)
        }
        implicitWidth: 168; implicitHeight: 36; radius: 10
        color: t.field; border.width: 1; border.color: num.activeFocus ? Qt.alpha(t.accent, 0.8) : t.line
        RowLayout {
            anchors.fill: parent; anchors.margins: 3; spacing: 0
            IconBtn { small: true; glyph: "−"; color: "transparent"; border.width: 0; implicitWidth: 30
                      enabled: st.enabled && st.val > st.row.min; onClicked: st.send(st.val - st.row.step) }
            TextInput {
                id: num
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                text: st.val.toFixed(st.digits)
                color: t.text; font.family: t.mono; font.pixelSize: 13
                selectByMouse: true; selectionColor: t.accent; selectedTextColor: t.accentText
                validator: DoubleValidator { bottom: st.row.min || 0; top: st.row.max || 0; decimals: st.digits }
                onEditingFinished: { const v = parseFloat(text); if (!isNaN(v)) st.send(v); else text = st.val.toFixed(st.digits) }
            }
            Label { visible: !!st.row.unit; text: st.row.unit || ""; color: t.faint; font.family: t.mono
                    font.pixelSize: 11; Layout.rightMargin: 4 }
            IconBtn { small: true; glyph: "+"; color: "transparent"; border.width: 0; implicitWidth: 30
                      enabled: st.enabled && st.val < st.row.max; onClicked: st.send(st.val + st.row.step) }
        }
    }

    // a choice from a list, opened as a popup with a filter for long lists
    component Dropdown: Rectangle {
        id: dd
        property var row: ({})
        readonly property var opts: row.options || []
        readonly property int idx: row.index || 0
        implicitWidth: Math.min(300, Math.max(150, cur.implicitWidth + 58 + (row.icons ? 28 : 0)))
        implicitHeight: 36; radius: 10
        color: dma.containsMouse ? t.hover : t.field
        border.width: 1; border.color: pop.opened ? Qt.alpha(t.accent, 0.8) : t.line
        RowLayout {
            anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 10; spacing: 8
            Image { visible: !!dd.row.icons; source: dd.row.icons ? "file://" + dd.row.icons[dd.idx] : ""
                    sourceSize: Qt.size(18, 18) }
            Label { id: cur; text: dd.opts[dd.idx] || ""; color: t.text; font.pixelSize: 13; elide: Text.ElideRight
                    Layout.fillWidth: true }
            Image { source: icon("pan-down-symbolic", t.dim); sourceSize: Qt.size(12, 12) }
        }
        MouseArea { id: dma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: { filter.text = ""; pop.open() } }
        Popup {
            id: pop
            y: dd.height + 4
            x: dd.width - width
            width: Math.max(dd.width, 280)
            height: Math.min(380, lv.contentHeight + (dd.opts.length > 10 ? 52 : 12))
            padding: 6
            background: Rectangle { radius: 12; color: t.raised2; border.color: t.line }
            onOpened: { lv.positionViewAtIndex(dd.idx, ListView.Center); if (dd.opts.length > 10) filter.forceActiveFocus() }
            ColumnLayout {
                anchors.fill: parent; spacing: 6
                TextField {
                    id: filter
                    visible: dd.opts.length > 10
                    Layout.fillWidth: true
                    placeholderText: "Filter"; placeholderTextColor: t.faint; color: t.text; font.pixelSize: 13
                    background: Rectangle { radius: 8; color: t.field; border.color: t.line2 }
                    Keys.onReturnPressed: { for (let i = 0; i < dd.opts.length; i++)
                        if (dd.opts[i].toLowerCase().indexOf(text.toLowerCase()) >= 0) { pop.close(); act(dd.row.id, i); return } }
                }
                ListView {
                    id: lv
                    Layout.fillWidth: true; Layout.fillHeight: true
                    clip: true; model: dd.opts; boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar { background: null
                        contentItem: Rectangle { implicitWidth: 4; radius: 2; color: Qt.alpha(t.text, 0.2) } }
                    delegate: Rectangle {
                        id: od
                        required property string modelData
                        required property int index
                        readonly property bool shown: !filter.text || modelData.toLowerCase().indexOf(filter.text.toLowerCase()) >= 0
                        width: lv.width; height: shown ? 34 : 0; visible: shown
                        radius: 8
                        color: oma.containsMouse ? t.hover : index === dd.idx ? Qt.alpha(t.accent, 0.14) : "transparent"
                        RowLayout {
                            anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10; spacing: 10
                            Image { visible: !!dd.row.icons; source: dd.row.icons ? "file://" + dd.row.icons[od.index] : ""
                                    sourceSize: Qt.size(18, 18) }
                            Label { text: od.modelData; color: od.index === dd.idx ? t.accent : t.text; font.pixelSize: 13
                                    elide: Text.ElideRight; Layout.fillWidth: true }
                        }
                        MouseArea { id: oma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: { pop.close(); if (od.index !== dd.idx) act(dd.row.id, od.index) } }
                    }
                }
            }
        }
    }

    // text field: sends as you type, or with its button (apply); keys adds a Record button
    component Entry: RowLayout {
        id: en
        property var row: ({})
        property bool recording: false
        spacing: 8
        onRowChanged: if (!tf.activeFocus || recording) tf.text = row.value || ""
        Component.onCompleted: tf.text = row.value || ""
        function send() { act(row.id, tf.text) }
        function keyName(e) {
            const named = { [Qt.Key_Return]: "RETURN", [Qt.Key_Space]: "SPACE", [Qt.Key_Tab]: "TAB",
                            [Qt.Key_Escape]: "ESCAPE", [Qt.Key_Print]: "PRINT", [Qt.Key_Delete]: "DELETE",
                            [Qt.Key_Left]: "LEFT", [Qt.Key_Right]: "RIGHT", [Qt.Key_Up]: "UP", [Qt.Key_Down]: "DOWN",
                            [Qt.Key_Backspace]: "BACKSPACE", [Qt.Key_Home]: "HOME", [Qt.Key_End]: "END" }
            if (named[e.key]) return named[e.key]
            if (e.key >= Qt.Key_F1 && e.key <= Qt.Key_F24) return "F" + (e.key - Qt.Key_F1 + 1)
            if (e.key >= 0x20 && e.key < 0x7f) return String.fromCharCode(e.key).toUpperCase()
            return ""
        }
        Rectangle {
            Layout.preferredWidth: en.row.keys || en.row.apply ? 230 : 300
            implicitHeight: 36; radius: 10
            color: en.recording ? Qt.alpha(t.accent, 0.12) : t.field
            border.width: 1; border.color: tf.activeFocus || en.recording ? Qt.alpha(t.accent, 0.8) : t.line
            TextField {
                id: tf
                anchors.fill: parent; anchors.leftMargin: 4; anchors.rightMargin: 4
                placeholderText: en.recording ? "Press the keys…" : (en.row.placeholder || "")
                placeholderTextColor: en.recording ? t.accent : t.faint
                color: t.text; font.pixelSize: 13; background: null
                font.family: en.row.keys ? t.mono : t.ui
                selectionColor: t.accent; selectedTextColor: t.accentText
                onTextEdited: if (!en.row.apply) en.send()
                Keys.onReturnPressed: if (en.row.apply) en.send()
                Keys.onPressed: e => {
                    if (!en.recording) return
                    e.accepted = true
                    if (e.key === Qt.Key_Escape) { en.recording = false; return }
                    const k = en.keyName(e)
                    if (!k) return   // a modifier on its own: wait for the key
                    const m = []
                    if (e.modifiers & Qt.MetaModifier) m.push("SUPER")
                    if (e.modifiers & Qt.ControlModifier) m.push("CTRL")
                    if (e.modifiers & Qt.AltModifier) m.push("ALT")
                    if (e.modifiers & Qt.ShiftModifier) m.push("SHIFT")
                    tf.text = m.concat([k]).join(" + ")
                    en.recording = false
                    en.send()
                }
                onActiveFocusChanged: if (!activeFocus) en.recording = false
            }
        }
        IconBtn { visible: !!en.row.keys; img: "input-keyboard-symbolic"; tip: "Record: press the keys"
                  danger: en.recording; onClicked: { en.recording = !en.recording; tf.forceActiveFocus() } }
        Btn { visible: !!en.row.apply; text: en.row.apply || ""; onClicked: en.send() }
    }

    component Swatch: Rectangle {
        id: sw
        property var row: ({})
        implicitWidth: 66; implicitHeight: 36; radius: 10
        color: t.field; border.width: 1; border.color: swm.containsMouse ? Qt.alpha(t.accent, 0.8) : t.line
        Rectangle {   // checkerboard shows through see-through colours
            anchors.fill: parent; anchors.margins: 5; radius: 6; clip: true; color: "#888"
            Grid { columns: 8; Repeater { model: 24; Rectangle { required property int index; width: 7; height: 7
                   color: (index + Math.floor(index / 8)) % 2 ? "#bbb" : "#777" } } }
            Rectangle { anchors.fill: parent; radius: 6; color: qcol(sw.row.value) }
        }
        MouseArea { id: swm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: colours.edit(sw.row) }
    }

    ColorDialog {
        id: colours
        property var row: ({})
        function edit(r) { row = r; selectedColor = qcol(r.value)
                           options = r.alpha === false ? 0 : ColorDialog.ShowAlphaChannel; open() }
        title: row.title || "Colour"
        onAccepted: act(row.id, hcol(selectedColor, row.alpha !== false))
    }

    // ================================================================ files
    FileDialog {
        id: files
        property var req: ({})
        property bool busy: false
        function show(p) {
            req = p
            title = p.title
            fileMode = p.save ? FileDialog.SaveFile : FileDialog.OpenFile
            nameFilters = (p.filters || []).concat(["All files (*)"])
            currentFolder = "file://" + (p.folder || "")
            if (p.save && p.name) selectedFile = "file://" + p.folder + "/" + p.name
            busy = true
            open()
        }
        onAccepted: { busy = false; hs.act(req.page, req.id, decodeURIComponent(String(selectedFile).replace("file://", ""))) }
        onRejected: busy = false
    }

    // ================================================================ questions
    Popup {
        id: ask
        property var q: ({})
        property int left: 0
        function show(question) {
            q = question
            left = question.countdown || 0
            open()
            if (left) tick.start()
        }
        function answer(value) {
            tick.stop(); close()
            hs.act(q.page, q.id, value === undefined ? (q.value || "") : value)
        }
        function cancel() {
            tick.stop(); close()
            if (q.cancel_id) hs.act(q.page, q.cancel_id, "")
        }
        anchors.centerIn: parent
        modal: true
        closePolicy: Popup.CloseOnEscape
        onClosed: tick.stop()
        width: 440; padding: 28
        background: Rectangle { radius: 18; color: t.raised2; border.color: t.line }
        Overlay.modal: Rectangle { color: Qt.alpha("#000000", 0.55) }
        enter: Transition {
            NumberAnimation { property: "scale"; from: 0.94; to: 1; duration: 160; easing.type: Easing.OutCubic }
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 140 }
        }
        Timer { id: tick; interval: 1000; repeat: true
                onTriggered: { ask.left--; if (ask.left <= 0) ask.cancel() } }
        ColumnLayout {
            anchors.fill: parent; spacing: 10
            Label { text: ask.q.title || ""; color: t.text; font.pixelSize: 19; font.weight: Font.Black
                    wrapMode: Text.WordWrap; Layout.fillWidth: true }
            Label { text: (ask.q.body || "").replace("{n}", ask.left); color: t.dim; font.pixelSize: 13
                    wrapMode: Text.WordWrap; Layout.fillWidth: true; lineHeight: 1.1 }
            Meter { visible: !!ask.q.countdown; Layout.fillWidth: true; height: 6; segments: ask.q.countdown || 1
                    value: ask.q.countdown ? ask.left / ask.q.countdown : 0 }
            Flow {   // a choice of several (which setup's pages to show)
                visible: (ask.q.choices || []).length > 0
                Layout.fillWidth: true; Layout.topMargin: 8; spacing: 8
                Repeater {
                    model: ask.q.choices || []
                    Btn { required property var modelData; text: modelData.label
                          primary: modelData.label.indexOf("(detected)") > 0; onClicked: ask.answer(modelData.value) }
                }
            }
            RowLayout {
                Layout.topMargin: 12; Layout.alignment: Qt.AlignRight; spacing: 8
                Btn { text: ask.q.cancel || "Cancel"; onClicked: ask.cancel() }
                Btn { visible: !!ask.q.ok; text: ask.q.ok || ""; danger: !!ask.q.danger; primary: !ask.q.danger
                      onClicked: ask.answer() }
            }
        }
    }
}
