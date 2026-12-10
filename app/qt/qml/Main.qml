import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: win
    width: 1120; height: 760
    minimumWidth: 820; minimumHeight: 520
    visible: true
    title: "Hyprsidius · " + hs.osLabel
    color: t.bg

    // ---------------------------------------------------------------- design tokens
    QtObject {
        id: t
        readonly property color bg: hs.theme.bg
        readonly property color panel: hs.theme.panel
        readonly property color raised: hs.theme.raised
        readonly property color hover: hs.theme.hover
        readonly property color line: hs.theme.line
        readonly property color text: hs.theme.text
        readonly property color dim: hs.theme.dim
        readonly property color faint: hs.theme.faint
        readonly property color accent: hs.theme.accent
        readonly property color accentText: hs.theme.accentText
        readonly property color danger: hs.theme.danger
        readonly property color good: hs.theme.good
        readonly property int r: 12
        readonly property string font: "Inter, Noto Sans, sans-serif"
    }
    font.family: t.font
    font.pixelSize: 14

    property string current: hs.nav.length ? hs.nav[0].key : ""
    property var currentNav: hs.nav.find(n => n.key === current) || ({})
    property string flashRow: ""

    function icon(name, col) { return "image://icon/" + name + (col ? "?" + col : "") }
    function go(key, row) {
        current = key
        flashRow = row || ""
        page.reload()
        if (row) jumpTimer.restart()
    }

    Connections {
        target: hs
        function onToast(msg) { toast.show(msg) }
        function onPageDirty(key) { if (key === win.current) page.reload() }
    }
    Shortcut { sequence: "Ctrl+F"; onActivated: search.forceActiveFocus() }
    Shortcut { sequence: "Escape"; onActivated: { if (search.text) search.text = "" } }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // ================================================================ sidebar
        Rectangle {
            Layout.fillHeight: true
            Layout.preferredWidth: 250
            color: t.panel
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: t.line }

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 14
                spacing: 12

                RowLayout {   // brand
                    spacing: 10
                    Layout.leftMargin: 4; Layout.topMargin: 4
                    Image { source: "../../icons/hyprsidius.svg"; sourceSize: Qt.size(28, 28); width: 28; height: 28 }
                    ColumnLayout {
                        spacing: 0
                        Label { text: "Hyprsidius"; color: t.text; font.pixelSize: 15; font.weight: Font.Bold }
                        Label { text: hs.osLabel + " · " + hs.version; color: t.faint; font.pixelSize: 11 }
                    }
                }

                Rectangle {   // search
                    Layout.fillWidth: true
                    height: 38; radius: 10
                    color: search.activeFocus ? t.hover : t.raised
                    border.width: 1
                    border.color: search.activeFocus ? Qt.alpha(t.accent, 0.7) : t.line
                    Behavior on color { ColorAnimation { duration: 120 } }
                    Image {
                        id: sIcon
                        anchors.left: parent.left; anchors.leftMargin: 11; anchors.verticalCenter: parent.verticalCenter
                        source: icon("system-search-symbolic", t.dim); sourceSize: Qt.size(16, 16)
                    }
                    TextField {
                        id: search
                        anchors.left: sIcon.right; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                        anchors.leftMargin: 4; anchors.rightMargin: 8
                        placeholderText: "Search settings"
                        placeholderTextColor: t.faint
                        color: t.text
                        background: null
                        font.pixelSize: 13
                        onTextChanged: results.model = hs.search(text)
                        Keys.onReturnPressed: if (results.count) results.itemAtIndex(0).open()
                    }
                    Label {
                        anchors.right: parent.right; anchors.rightMargin: 10; anchors.verticalCenter: parent.verticalCenter
                        visible: !search.text && !search.activeFocus
                        text: "Ctrl F"; color: t.faint; font.pixelSize: 10; font.weight: Font.DemiBold
                    }
                }

                // ---- page list, grouped
                ListView {
                    id: navList
                    visible: !search.text
                    Layout.fillWidth: true; Layout.fillHeight: true
                    clip: true
                    model: hs.nav
                    spacing: 2
                    boundsBehavior: Flickable.StopAtBounds
                    section.property: "group"
                    section.delegate: Label {
                        required property string section
                        width: navList.width
                        topPadding: 14; bottomPadding: 6; leftPadding: 10
                        text: section.toUpperCase()
                        color: t.faint; font.pixelSize: 10; font.weight: Font.Bold; font.letterSpacing: 1.4
                    }
                    delegate: Rectangle {
                        required property var modelData
                        readonly property bool sel: modelData.key === win.current
                        width: navList.width; height: 36; radius: 8
                        color: sel ? Qt.alpha(t.accent, 0.14) : ma.containsMouse ? t.hover : "transparent"
                        Behavior on color { ColorAnimation { duration: 120 } }
                        Rectangle {
                            visible: parent.sel
                            width: 3; height: 18; radius: 2; color: t.accent
                            anchors.left: parent.left; anchors.leftMargin: 2; anchors.verticalCenter: parent.verticalCenter
                        }
                        RowLayout {
                            anchors.fill: parent; anchors.leftMargin: 14; anchors.rightMargin: 10
                            spacing: 12
                            Image {
                                source: icon(modelData.icon, parent.parent.sel ? t.accent : t.dim)
                                sourceSize: Qt.size(16, 16)
                            }
                            Label {
                                Layout.fillWidth: true
                                text: modelData.title
                                color: parent.parent.sel ? t.text : Qt.alpha(t.text, 0.78)
                                font.pixelSize: 13
                                font.weight: parent.parent.sel ? Font.DemiBold : Font.Normal
                            }
                            Rectangle {   // not moved to the new look yet
                                visible: !modelData.ready
                                width: 5; height: 5; radius: 3; color: t.faint
                            }
                        }
                        MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: win.go(modelData.key) }
                    }
                }

                // ---- search results
                ListView {
                    id: results
                    visible: !!search.text
                    Layout.fillWidth: true; Layout.fillHeight: true
                    clip: true; spacing: 2
                    delegate: Rectangle {
                        required property var modelData
                        required property int index
                        function open() { win.go(modelData.key, modelData.row) }
                        width: results.width; height: 46; radius: 8
                        color: rma.containsMouse || (index === 0 && search.activeFocus) ? t.hover : "transparent"
                        ColumnLayout {
                            anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 8
                            spacing: 1
                            Item { Layout.fillHeight: true }
                            Label { text: modelData.title; color: t.text; font.pixelSize: 13; elide: Text.ElideRight
                                    Layout.fillWidth: true }
                            Label { text: modelData.where; color: t.faint; font.pixelSize: 11; elide: Text.ElideRight
                                    Layout.fillWidth: true }
                            Item { Layout.fillHeight: true }
                        }
                        MouseArea { id: rma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: parent.open() }
                    }
                    Label {
                        visible: results.count === 0
                        anchors.horizontalCenter: parent.horizontalCenter; y: 24
                        text: "Nothing found"; color: t.faint
                    }
                }
            }
        }

        // ================================================================ page
        Item {
            Layout.fillWidth: true; Layout.fillHeight: true

            Flickable {
                id: flick
                anchors.fill: parent
                contentWidth: width
                contentHeight: col.height + 64
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {
                    policy: ScrollBar.AsNeeded
                    contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Qt.alpha(t.text, 0.18) }
                }

                Column {
                    id: col
                    width: Math.min(flick.width - 64, 760)
                    x: (flick.width - width) / 2
                    y: 36
                    spacing: 28

                    // ---- header
                    Column {
                        width: parent.width
                        spacing: 6
                        Label { text: win.currentNav.title || ""; color: t.text; font.pixelSize: 30
                                font.weight: Font.Bold; font.letterSpacing: -0.6 }
                        Label { text: win.currentNav.desc || ""; color: t.dim; font.pixelSize: 14
                                width: parent.width; wrapMode: Text.WordWrap }
                    }

                    Repeater {
                        id: page
                        function reload() { model = hs.sections(win.current) }
                        Component.onCompleted: reload()
                        delegate: Section { required property var modelData; sec: modelData; width: col.width }
                    }
                }
            }

            Timer {   // pages that change by themselves (Programs) refresh while shown
                interval: Math.max(1, hs.live(win.current)) * 1000
                running: hs.live(win.current) > 0 && win.active
                repeat: true
                onTriggered: page.reload()
            }
            Timer {
                id: jumpTimer; interval: 60
                onTriggered: {
                    const it = findRow(col, win.flashRow)
                    if (it) {
                        const p = it.mapToItem(col, 0, 0)
                        flick.contentY = Math.max(0, Math.min(p.y - 120, flick.contentHeight - flick.height))
                        it.flash()
                    }
                }
                function findRow(item, id) {
                    if (!item) return null
                    if (item.rowId !== undefined && item.rowId === id) return item
                    for (let i = 0; i < item.children.length; i++) {
                        const f = findRow(item.children[i], id)
                        if (f) return f
                    }
                    return null
                }
            }
        }
    }

    // ================================================================ toast
    Rectangle {
        id: toast
        property string msg: ""
        function show(m) { msg = m; opacity = 1; hideTimer.restart() }
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom; anchors.bottomMargin: 28
        width: toastLabel.implicitWidth + 40; height: 42; radius: 21
        color: t.hover; border.color: t.line
        opacity: 0; visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 180 } }
        Label { id: toastLabel; anchors.centerIn: parent; text: toast.msg; color: t.text; font.pixelSize: 13 }
        Timer { id: hideTimer; interval: 3200; onTriggered: toast.opacity = 0 }
    }

    // ================================================================ components
    component Section: Column {
        property var sec
        spacing: 10
        Label {
            visible: !!sec.title
            text: (sec.title || "").toUpperCase()
            color: t.faint; font.pixelSize: 11; font.weight: Font.Bold; font.letterSpacing: 1.2
            leftPadding: 4
        }
        Label {
            visible: !!sec.desc
            text: sec.desc || ""; color: t.dim; font.pixelSize: 13
            width: parent.width; wrapMode: Text.WordWrap; leftPadding: 4
        }
        Rectangle {
            width: parent.width
            height: rows.height
            radius: t.r
            color: t.raised
            border.width: 1; border.color: t.line
            Column {
                id: rows
                width: parent.width
                Repeater {
                    model: sec.rows
                    delegate: RowItem {
                        required property var modelData
                        required property int index
                        row: modelData
                        width: rows.width
                        last: index === sec.rows.length - 1
                    }
                }
            }
        }
    }

    component RowItem: Item {
        id: ri
        property var row
        property bool last: false
        property string rowId: row.id || ""
        function flash() { flashAnim.restart() }
        implicitHeight: Math.max(row.type === "process" ? 72 : row.type === "stat" ? 112 : row.type === "notice" ? 150 : 58,
                                 textCol.implicitHeight + 24)
        height: implicitHeight

        Rectangle {   // hover and search highlight
            id: hl
            anchors.fill: parent; anchors.margins: 1
            radius: t.r - 1
            color: hoverArea.containsMouse && row.type !== "stat" && row.type !== "notice" ? Qt.alpha(t.text, 0.025)
                                                                                         : "transparent"
            border.width: 0; border.color: t.accent
            SequentialAnimation {
                id: flashAnim
                PropertyAction { target: hl; property: "border.width"; value: 2 }
                ColorAnimation { target: hl; property: "color"; to: Qt.alpha(t.accent, 0.16); duration: 150 }
                PauseAnimation { duration: 1600 }
                ColorAnimation { target: hl; property: "color"; to: "transparent"; duration: 400 }
                PropertyAction { target: hl; property: "border.width"; value: 0 }
            }
        }
        MouseArea { id: hoverArea; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.NoButton }
        Rectangle { visible: !ri.last; height: 1; color: t.line
                    anchors.bottom: parent.bottom; anchors.left: parent.left; anchors.right: parent.right
                    anchors.leftMargin: 18 }

        // ---- stat: big number and a bar
        ColumnLayout {
            visible: row.type === "stat"
            anchors.fill: parent; anchors.margins: 20
            spacing: 10
            RowLayout {
                Label { text: (row.title || "").toUpperCase(); color: t.faint; font.pixelSize: 11
                        font.weight: Font.Bold; font.letterSpacing: 1.2; Layout.fillWidth: true }
                Label { text: row.value || ""; color: t.text; font.pixelSize: 30; font.weight: Font.Bold }
                Label { text: row.unit || ""; color: t.dim; font.pixelSize: 14; Layout.alignment: Qt.AlignBaseline }
            }
            Bar { Layout.fillWidth: true; height: 8; value: row.ratio || 0 }
            Label { text: row.note || ""; color: t.dim; font.pixelSize: 12 }
        }

        // ---- notice: page not moved yet
        ColumnLayout {
            visible: row.type === "notice"
            anchors.centerIn: parent
            width: parent.width - 60
            spacing: 10
            Label { text: row.title || ""; color: t.text; font.pixelSize: 16; font.weight: Font.DemiBold
                    Layout.alignment: Qt.AlignHCenter }
            Label { text: row.subtitle || ""; color: t.dim; font.pixelSize: 13; wrapMode: Text.WordWrap
                    horizontalAlignment: Text.AlignHCenter; Layout.fillWidth: true }
            Btn { text: row.label || ""; primary: true; Layout.alignment: Qt.AlignHCenter
                  onClicked: hs.act(win.current, row.id, "") }
        }

        // ---- standard rows
        RowLayout {
            visible: row.type !== "stat" && row.type !== "notice"
            anchors.fill: parent
            anchors.leftMargin: 18; anchors.rightMargin: 14
            spacing: 14

            Rectangle {   // app icon tile
                visible: row.type === "process"
                width: 40; height: 40; radius: 10; color: t.hover
                Image { anchors.centerIn: parent; source: row.icon ? icon(row.icon) : ""; sourceSize: Qt.size(28, 28) }
            }
            ColumnLayout {
                id: textCol
                Layout.fillWidth: true
                spacing: 3
                Label { text: row.title || ""; color: t.text; font.pixelSize: 14
                        font.weight: row.type === "process" ? Font.DemiBold : Font.Medium
                        elide: Text.ElideRight; Layout.fillWidth: true }
                Label { visible: !!row.subtitle; text: row.subtitle || ""; color: t.dim; font.pixelSize: 12
                        elide: row.type === "process" ? Text.ElideRight : Text.ElideNone
                        wrapMode: row.type === "process" ? Text.NoWrap : Text.WordWrap
                        maximumLineCount: row.type === "process" ? 1 : 3
                        Layout.fillWidth: true }
                Row {
                    visible: row.type === "process"
                    spacing: 6
                    Repeater {
                        model: row.pills || []
                        Pill { required property var modelData; text: modelData; tint: t.accent }
                    }
                    Pill { text: "PID " + (row.pid || ""); tint: t.dim }
                }
            }

            // ---- controls by type
            Label { visible: row.type === "info" && !!row.value; text: row.value || ""; color: t.dim; font.pixelSize: 13 }
            Toggle {
                visible: row.type === "switch"
                checked: !!row.value
                onToggled: hs.act(win.current, row.id, checked)
            }
            ColumnLayout {   // process memory
                visible: row.type === "process"
                spacing: 6
                Layout.preferredWidth: 110; Layout.maximumWidth: 110
                Label { text: row.mem || ""; color: t.text; font.pixelSize: 13; font.weight: Font.DemiBold
                        Layout.alignment: Qt.AlignRight }
                Bar { Layout.fillWidth: true; height: 4; value: row.ratio || 0 }
            }
            Row {
                visible: row.type === "process"
                spacing: 8
                layoutDirection: Qt.RightToLeft
                Layout.preferredWidth: 72
                Pill { visible: !!row.self; text: "This app"; tint: t.dim; anchors.verticalCenter: parent.verticalCenter }
                RoundBtn { visible: !row.self; glyph: "■"; danger: true; tip: "Force quit (unsaved work is lost)"
                           onClicked: confirm.ask(row) }
                RoundBtn { visible: !row.self; glyph: "✕"; tip: "Close (asks it to quit)"
                           onClicked: hs.act(win.current, row.id, "close") }
            }
            Btn { visible: row.type === "button"; text: row.label || ""; primary: row.style === "primary"
                  danger: row.style === "danger"; onClicked: hs.act(win.current, row.id, "") }
        }
    }

    component Pill: Rectangle {
        property alias text: pl.text
        property color tint: t.accent
        height: 20; radius: 10; width: pl.implicitWidth + 16
        color: Qt.alpha(tint, 0.14)
        Label { id: pl; anchors.centerIn: parent; color: tint; font.pixelSize: 11; font.weight: Font.Bold }
    }

    component Bar: Rectangle {
        property real value: 0
        radius: height / 2; color: Qt.alpha(t.text, 0.08)
        Rectangle {
            width: Math.max(parent.height, parent.width * Math.min(1, value)); height: parent.height; radius: parent.radius
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0; color: Qt.darker(t.accent, 1.25) }
                GradientStop { position: 1; color: t.accent }
            }
            Behavior on width { NumberAnimation { duration: 300; easing.type: Easing.OutCubic } }
        }
    }

    component Toggle: Item {
        id: tg
        property bool checked: false
        signal toggled()
        width: 44; height: 24
        Rectangle {
            anchors.fill: parent; radius: 12
            color: tg.checked ? t.accent : Qt.alpha(t.text, 0.14)
            Behavior on color { ColorAnimation { duration: 140 } }
            Rectangle {
                width: 18; height: 18; radius: 9; y: 3
                x: tg.checked ? parent.width - width - 3 : 3
                color: tg.checked ? t.accentText : t.text
                Behavior on x { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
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
        height: 34; radius: 9; width: bl.implicitWidth + 32
        color: primary ? (bma.containsMouse ? Qt.lighter(t.accent, 1.08) : t.accent)
             : danger ? Qt.alpha(t.danger, bma.containsMouse ? 0.28 : 0.18)
             : (bma.containsMouse ? t.hover : Qt.alpha(t.text, 0.07))
        border.width: primary || danger ? 0 : 1; border.color: t.line
        Behavior on color { ColorAnimation { duration: 120 } }
        Label { id: bl; anchors.centerIn: parent; font.pixelSize: 13; font.weight: Font.DemiBold
                color: bt.primary ? t.accentText : bt.danger ? t.danger : t.text }
        MouseArea { id: bma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: bt.clicked() }
    }

    component RoundBtn: Rectangle {
        id: rb
        property string glyph: ""
        property string tip: ""
        property bool danger: false
        signal clicked()
        width: 32; height: 32; radius: 16
        color: danger ? Qt.alpha(t.danger, rma2.containsMouse ? 0.32 : 0.18) : (rma2.containsMouse ? t.hover : Qt.alpha(t.text, 0.07))
        Behavior on color { ColorAnimation { duration: 120 } }
        Label { anchors.centerIn: parent; text: rb.glyph; color: rb.danger ? t.danger : t.text
                font.pixelSize: rb.danger ? 10 : 12; font.weight: Font.Bold }
        MouseArea { id: rma2; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: rb.clicked() }
        ToolTip.visible: rma2.containsMouse && tip !== ""
        ToolTip.text: tip
        ToolTip.delay: 500
    }

    // ================================================================ force-quit confirmation
    Popup {
        id: confirm
        property var row: ({})
        function ask(r) { row = r; open() }
        anchors.centerIn: parent
        modal: true
        width: 380; padding: 24
        background: Rectangle { radius: 16; color: t.raised; border.color: t.line }
        Overlay.modal: Rectangle { color: Qt.alpha("#000000", 0.5) }
        ColumnLayout {
            anchors.fill: parent; spacing: 10
            Label { text: "Force quit " + (confirm.row.title || "") + "?"; color: t.text; font.pixelSize: 17
                    font.weight: Font.Bold; wrapMode: Text.WordWrap; Layout.fillWidth: true }
            Label { text: "It stops at once. Anything unsaved in it is lost."; color: t.dim; font.pixelSize: 13
                    wrapMode: Text.WordWrap; Layout.fillWidth: true }
            RowLayout {
                Layout.topMargin: 10; Layout.alignment: Qt.AlignRight; spacing: 8
                Btn { text: "Cancel"; onClicked: confirm.close() }
                Btn { text: "Force quit"; danger: true
                      onClicked: { hs.act(win.current, confirm.row.id, "force"); confirm.close() } }
            }
        }
    }
}
