import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ApplicationWindow {
    id: win
    width: 420
    height: 780
    minimumWidth: 380
    minimumHeight: 660
    visible: false
    title: "mvpn"
    color: th.bg

    // ------------------------------------------------------------ theme
    QtObject {
        id: th
        readonly property color bg: "#0a101c"
        readonly property color surface: "#121a2b"
        readonly property color surface2: "#182236"
        readonly property color hover: "#1f2b43"
        readonly property color border: "#22304a"
        readonly property color text: "#eef2f8"
        readonly property color muted: "#8a97ad"
        readonly property color faint: "#5b6880"
        readonly property color green: "#22c55e"
        readonly property color red: "#f43f5e"
        readonly property color amber: "#f59e0b"
        readonly property color blue: "#60a5fa"
        readonly property int radius: 16
    }
    function alpha(c, a) { return Qt.rgba(c.r, c.g, c.b, a) }
    function hex(c) { return c.toString().replace("#", "").slice(-6) }
    function fmtBytes(n) {
        var u = ["B", "KB", "MB", "GB", "TB"]; var i = 0
        while (n >= 1024 && i < u.length - 1) { n /= 1024; i++ }
        return (i === 0 ? n.toFixed(0) : n.toFixed(1)) + " " + u[i]
    }
    function fmtDur(s) {
        s = Math.max(0, Math.floor(s))
        var h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), sec = s % 60
        function p(x) { return (x < 10 ? "0" : "") + x }
        return (h > 0 ? h + ":" + p(m) : m) + ":" + p(sec)
    }
    function msColor(ms) { return ms === undefined ? th.faint : ms < 60 ? th.green : ms < 150 ? th.amber : th.red }

    // ------------------------------------------------------------ state
    property var st: null
    // Lists only change when you edit them, but status arrives every second with new
    // counters. Keep these as separate, stable copies so list rows (and their icons)
    // aren't torn down and rebuilt every second.
    property var appsByMode: ({ exclude: [], include: [] })
    property var splitList: []
    property var activeEntries: ({})
    property string _appsJ: ""
    property string _splitJ: ""
    property string _activeJ: ""
    property bool online: false
    property string downMsg: "Starting..."
    property var relays: []
    property var tree: []
    property var names: ({})
    property var latency: ({})
    property bool latencyLoading: false
    property bool busy: false
    property string busyOp: ""
    property var prefs: ({ favs: [], recents: [] })
    property var account: null
    property var apps: []
    property var appByTarget: ({})
    readonly property bool loggedIn: st !== null && st.logged_in === true
    readonly property string vstate: {
        if (!st) return "down"
        if (busy && busyOp === "connect") return "connecting"
        if (st.connected) return (st.handshake && st.now - st.handshake < 180) ? "secure" : "connecting"
        return st.lockdown ? "blocked" : "unsecured"
    }
    readonly property color stateColor: vstate === "secure" ? th.green
                                       : (vstate === "connecting" || vstate === "blocked") ? th.amber : th.red
    readonly property string curFilter: st ? st.relay_filter : ""

    property var pending: ({})
    function rpc(op, args, cb) {
        var id = backend.call(op, JSON.stringify(args || {}))
        if (cb) pending[id] = cb
    }
    Connections {
        target: backend
        function onStatus(s) {
            var r = JSON.parse(s)
            if (!r.ok) { online = false; downMsg = r.out || "Service unavailable"; return }
            var was = loggedIn
            online = true
            var d = r.data
            var j = JSON.stringify(d.apps || {})
            if (j !== _appsJ) { _appsJ = j; appsByMode = d.apps || { exclude: [], include: [] } }
            j = JSON.stringify(d.split || [])
            if (j !== _splitJ) { _splitJ = j; splitList = d.split || [] }
            j = JSON.stringify(d.active_entries || {})
            if (j !== _activeJ) { _activeJ = j; activeEntries = d.active_entries || {} }
            st = d
            if (loggedIn && relays.length === 0 && !relaysLoading) loadRelays()
            if (loggedIn && !was) loadAccount()
        }
        function onResult(id, s) {
            var cb = pending[id]
            delete pending[id]
            if (cb) cb(JSON.parse(s))
        }
    }

    property bool relaysLoading: false
    function loadRelays() {
        relaysLoading = true
        rpc("relays", {}, function (r) {
            relaysLoading = false
            if (!r.ok) return
            relays = r.data
            buildTree()
            loadLatency()
        })
    }
    function loadLatency() {
        if (latencyLoading) return
        latencyLoading = true
        rpc("latency", {}, function (r) { latencyLoading = false; if (r.ok) latency = r.data })
    }
    function loadAccount() {
        rpc("account", {}, function (r) { account = r.ok ? r.data : null })
    }
    function buildTree() {
        var cs = {}, nm = {}
        for (var i = 0; i < relays.length; i++) {
            var rl = relays[i]
            var cc = rl.location.split("-")[0]
            var c = cs[cc] || (cs[cc] = { code: cc, name: rl.country, cities: {} })
            var city = c.cities[rl.location] || (c.cities[rl.location] = { code: rl.location, name: rl.city, country: rl.country, relays: [] })
            city.relays.push(rl.hostname)
        }
        var arr = []
        for (var k in cs) {
            var co = cs[k], cl = []
            nm[k] = { title: co.name, sub: "", code: k.toUpperCase(), kind: "country" }
            for (var l in co.cities) {
                var ct = co.cities[l]
                ct.relays.sort()
                cl.push(ct)
                nm[l] = { title: ct.name, sub: co.name, code: k.toUpperCase(), kind: "city" }
                for (var j = 0; j < ct.relays.length; j++)
                    nm[ct.relays[j]] = { title: ct.relays[j], sub: ct.name + ", " + co.name, code: k.toUpperCase(), kind: "relay" }
            }
            cl.sort(function (a, b) { return a.name.localeCompare(b.name) })
            arr.push({ code: k, name: co.name, cities: cl,
                       count: cl.reduce(function (s, x) { return s + x.relays.length }, 0) })
        }
        arr.sort(function (a, b) { return a.name.localeCompare(b.name) })
        names = nm
        tree = arr
    }
    function cityMs(loc) { return latency[loc] }
    function countryMs(c) {
        var best
        for (var i = 0; i < c.cities.length; i++) {
            var m = latency[c.cities[i].code]
            if (m !== undefined && (best === undefined || m < best)) best = m
        }
        return best
    }
    function filterMs(f) {
        if (!f) return undefined
        var n = names[f]
        if (!n) return undefined
        if (n.kind === "city") return latency[f]
        if (n.kind === "relay") return latency[f.split("-").slice(0, 2).join("-")]
        for (var i = 0; i < tree.length; i++) if (tree[i].code === f) return countryMs(tree[i])
        return undefined
    }
    function fastest() {
        var best = "", bm
        for (var k in latency) if (bm === undefined || latency[k] < bm) { bm = latency[k]; best = k }
        return best
    }

    function loadPrefs() {
        try { var p = JSON.parse(backend.prefs()); prefs = { favs: p.favs || [], recents: p.recents || [] } } catch (e) {}
    }
    function savePrefs() { backend.savePrefs(JSON.stringify(prefs)) }
    function isFav(f) { return prefs.favs.indexOf(f) >= 0 }
    function toggleFav(f) {
        var a = prefs.favs.slice(), i = a.indexOf(f)
        if (i >= 0) a.splice(i, 1); else a.push(f)
        prefs = { favs: a, recents: prefs.recents }
        savePrefs()
    }
    function addRecent(f) {
        if (!f) return
        var a = prefs.recents.filter(function (x) { return x !== f })
        a.unshift(f)
        prefs = { favs: prefs.favs, recents: a.slice(0, 4) }
        savePrefs()
    }

    function act(op, args, okMsg, after) {
        busy = true
        busyOp = op
        rpc(op, args, function (r) {
            busy = false
            busyOp = ""
            if (!r.ok) toast(r.out || "Something went wrong", true)
            else if (okMsg) toast(okMsg, false)
            if (after) after(r)
        })
    }
    function connectTo(f) {
        act("connect", { filter: f }, "", function (r) { if (r.ok) addRecent(f) })
    }
    function setOpt(key, on) { act("set", { key: key, value: on === true ? "on" : on === false ? "off" : on }) }

    Component.onCompleted: {
        loadPrefs()
        apps = JSON.parse(backend.installedApps())
        var m = {}
        for (var i = 0; i < apps.length; i++) m[apps[i].target] = apps[i]
        appByTarget = m
    }
    onClosing: function (close) {
        // closing the window (Super+Q too) leaves mvpn and the VPN running in the tray; Quit is in the tray menu.
        // With no tray to come back from, closing quits.
        close.accepted = false
        win.hide()
        if (!backend.trayAvailable()) backend.quitAll()
    }

    // ------------------------------------------------------------ components
    component Icon: Image {
        property string name: "app"
        property color tint: th.text
        width: 20; height: 20
        sourceSize: Qt.size(width * 2, height * 2)
        source: "image://svg/" + name + "/" + hex(tint)
        smooth: true
        fillMode: Image.PreserveAspectFit
    }

    component Spinner: Icon {
        name: "loader"
        RotationAnimator on rotation { from: 0; to: 360; duration: 900; loops: Animation.Infinite; running: visible }
    }

    component IconButton: Rectangle {
        id: ib
        property string icon: "x"
        property color tint: th.muted
        property int size: 36
        property string tip: ""
        signal clicked()
        width: size; height: size; radius: size / 2
        color: ma.containsMouse ? th.hover : "transparent"
        Behavior on color { ColorAnimation { duration: 120 } }
        Icon { anchors.centerIn: parent; name: ib.icon; tint: ib.tint; width: ib.size * 0.55; height: width }
        MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: ib.clicked() }
        ToolTip.visible: tip !== "" && ma.containsMouse
        ToolTip.text: tip
        ToolTip.delay: 500
    }

    component Card: Rectangle {
        color: th.surface
        radius: th.radius
        border.color: th.border
        border.width: 1
    }

    component Pill: Rectangle {
        id: pill
        property string text: ""
        property string icon: ""
        property string kind: "primary"    // primary | danger | ghost | subtle
        property bool loading: false
        property bool enabled2: true
        property int h: 52
        signal clicked()
        implicitHeight: h
        implicitWidth: row.implicitWidth + 40
        radius: h / 2
        opacity: enabled2 ? 1 : 0.5
        color: kind === "primary" ? (pm.containsMouse ? "#2bd468" : th.green)
             : kind === "danger" ? (pm.containsMouse ? alpha(th.red, 0.24) : alpha(th.red, 0.14))
             : kind === "subtle" ? (pm.containsMouse ? th.hover : th.surface2)
             : (pm.containsMouse ? th.hover : "transparent")
        border.color: kind === "danger" ? alpha(th.red, 0.5) : kind === "ghost" ? th.border : "transparent"
        border.width: 1
        Behavior on color { ColorAnimation { duration: 140 } }
        scale: pm.pressed ? 0.98 : 1
        Behavior on scale { NumberAnimation { duration: 90 } }
        Row {
            id: row
            anchors.centerIn: parent
            spacing: 10
            Spinner { visible: pill.loading; width: 18; height: 18; anchors.verticalCenter: parent.verticalCenter
                      tint: pill.kind === "primary" ? "#06240f" : th.text }
            Icon { visible: !pill.loading && pill.icon !== ""; name: pill.icon; width: 18; height: 18
                   anchors.verticalCenter: parent.verticalCenter
                   tint: pill.kind === "primary" ? "#06240f" : pill.kind === "danger" ? th.red : th.text }
            Text { text: pill.text; anchors.verticalCenter: parent.verticalCenter
                   color: pill.kind === "primary" ? "#06240f" : pill.kind === "danger" ? th.red : th.text
                   font.pixelSize: pill.h > 44 ? 16 : 14; font.weight: Font.DemiBold }
        }
        MouseArea { id: pm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    enabled: pill.enabled2 && !pill.loading; onClicked: pill.clicked() }
    }

    component Toggle: Rectangle {
        id: tg
        property bool checked: false
        property bool locked: false
        signal toggled(bool on)
        width: 46; height: 26; radius: 13
        color: checked ? th.green : th.surface2
        border.color: checked ? th.green : th.border
        opacity: locked ? 0.6 : 1
        Behavior on color { ColorAnimation { duration: 150 } }
        Rectangle {
            width: 20; height: 20; radius: 10; y: 3
            x: tg.checked ? tg.width - width - 3 : 3
            color: "white"
            Behavior on x { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
        }
        MouseArea { anchors.fill: parent; cursorShape: tg.locked ? Qt.ArrowCursor : Qt.PointingHandCursor
                    enabled: !tg.locked && !busy; onClicked: tg.toggled(!tg.checked) }
    }

    component CodeBadge: Rectangle {
        property string code: ""
        width: 38; height: 28; radius: 8
        color: th.surface2
        border.color: th.border
        Text { anchors.centerIn: parent; text: parent.code; color: th.text; font.pixelSize: 12
               font.weight: Font.Bold; font.letterSpacing: 0.5 }
    }

    component MsChip: Row {
        property var ms
        spacing: 6
        visible: ms !== undefined
        Rectangle { width: 7; height: 7; radius: 4; color: msColor(parent.ms); anchors.verticalCenter: parent.verticalCenter }
        Text { text: parent.ms + " ms"; color: th.muted; font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter }
    }

    component SectionLabel: Text {
        color: th.faint
        font.pixelSize: 11
        font.weight: Font.DemiBold
        font.letterSpacing: 1.2
        font.capitalization: Font.AllUppercase
    }

    component Header: Item {
        id: hd
        property string title: ""
        property bool back: true
        default property alias extra: right.data
        implicitHeight: 56
        Layout.fillWidth: true
        IconButton { visible: hd.back; icon: "back"; tint: th.text; anchors.left: parent.left; anchors.leftMargin: 8
                     anchors.verticalCenter: parent.verticalCenter; onClicked: stack.pop() }
        Text { text: hd.title; color: th.text; font.pixelSize: 18; font.weight: Font.DemiBold
               anchors.left: parent.left; anchors.leftMargin: hd.back ? 52 : 20; anchors.verticalCenter: parent.verticalCenter }
        Row { id: right; anchors.right: parent.right; anchors.rightMargin: 10; anchors.verticalCenter: parent.verticalCenter; spacing: 2 }
    }

    component SearchField: TextField {
        id: sf
        implicitHeight: 44
        leftPadding: 42
        rightPadding: 36
        color: th.text
        placeholderTextColor: th.faint
        font.pixelSize: 14
        selectByMouse: true
        background: Rectangle { radius: 12; color: th.surface; border.color: sf.activeFocus ? th.green : th.border; border.width: 1
                                Behavior on border.color { ColorAnimation { duration: 120 } } }
        Icon { name: "search"; tint: th.faint; width: 18; height: 18; x: 14; anchors.verticalCenter: parent.verticalCenter }
        IconButton { visible: sf.text !== ""; icon: "x"; size: 28; anchors.right: parent.right; anchors.rightMargin: 6
                     anchors.verticalCenter: parent.verticalCenter; onClicked: sf.text = "" }
    }

    component SettingRow: Item {
        id: sr
        property string icon: ""
        property string title: ""
        property string desc: ""
        property bool checked: false
        property bool locked: false
        signal toggled(bool on)
        width: parent ? parent.width : 300
        height: Math.max(56, col.implicitHeight + 24)
        Rectangle { visible: sr.icon !== ""; width: 34; height: 34; radius: 10; color: th.surface2; x: 16
                    anchors.verticalCenter: parent.verticalCenter
                    Icon { anchors.centerIn: parent; name: sr.icon; width: 18; height: 18; tint: th.muted } }
        Column {
            id: col
            anchors.left: parent.left; anchors.leftMargin: sr.icon !== "" ? 62 : 16
            anchors.right: tgl.left; anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            spacing: 3
            Text { text: sr.title; color: th.text; font.pixelSize: 14; font.weight: Font.Medium; width: parent.width; wrapMode: Text.WordWrap }
            Text { visible: sr.desc !== ""; text: sr.desc; color: th.muted; font.pixelSize: 12; width: parent.width; wrapMode: Text.WordWrap; lineHeight: 1.15 }
        }
        Toggle { id: tgl; anchors.right: parent.right; anchors.rightMargin: 16; anchors.verticalCenter: parent.verticalCenter
                 checked: sr.checked; locked: sr.locked; onToggled: function (on) { sr.toggled(on) } }
    }

    component Divider: Rectangle { height: 1; color: th.border; width: parent ? parent.width - 32 : 0; x: 16 }

    component ActionRow: Rectangle {
        id: ar
        property string icon: ""
        property string title: ""
        property string desc: ""
        property color tint: th.text
        property bool loading: false
        signal clicked()
        width: parent ? parent.width : 300
        height: Math.max(54, c2.implicitHeight + 22)
        radius: th.radius
        color: am.containsMouse ? th.hover : "transparent"
        Rectangle { width: 34; height: 34; radius: 10; color: th.surface2; x: 16; anchors.verticalCenter: parent.verticalCenter
                    Icon { anchors.centerIn: parent; name: ar.icon; width: 18; height: 18; tint: ar.tint === th.text ? th.muted : ar.tint } }
        Column { id: c2; anchors.left: parent.left; anchors.leftMargin: 62; anchors.right: parent.right; anchors.rightMargin: 44; anchors.verticalCenter: parent.verticalCenter; spacing: 3
            Text { text: ar.title; color: ar.tint; font.pixelSize: 14; font.weight: Font.Medium }
            Text { visible: ar.desc !== ""; text: ar.desc; color: th.muted; font.pixelSize: 12; width: parent.width; wrapMode: Text.WordWrap } }
        Spinner { visible: ar.loading; width: 18; height: 18; tint: th.muted; anchors.right: parent.right; anchors.rightMargin: 18; anchors.verticalCenter: parent.verticalCenter }
        Icon { visible: !ar.loading; name: "chevron-right"; width: 18; height: 18; tint: th.faint; anchors.right: parent.right
               anchors.rightMargin: 18; anchors.verticalCenter: parent.verticalCenter }
        MouseArea { id: am; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: ar.clicked() }
    }

    // ------------------------------------------------------------ toast
    function toast(msg, err) { toastText.text = msg; toastBox.err = err; toastBox.opacity = 1; toastTimer.restart() }
    Rectangle {
        id: toastBox
        property bool err: false
        z: 100
        opacity: 0
        visible: opacity > 0
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 24
        width: Math.min(parent.width - 32, toastRow.implicitWidth + 36)
        height: toastRow.implicitHeight + 24
        radius: 14
        color: err ? "#3a1420" : "#123222"
        border.color: err ? alpha(th.red, 0.5) : alpha(th.green, 0.5)
        Behavior on opacity { NumberAnimation { duration: 200 } }
        Row {
            id: toastRow
            anchors.centerIn: parent
            spacing: 10
            Icon { name: toastBox.err ? "alert" : "check-circle"; tint: toastBox.err ? th.red : th.green; width: 18; height: 18 }
            Text { id: toastText; color: th.text; font.pixelSize: 13; wrapMode: Text.WordWrap
                   width: Math.min(implicitWidth, win.width - 110) }
        }
        MouseArea { anchors.fill: parent; onClicked: toastBox.opacity = 0 }
        Timer { id: toastTimer; interval: 4500; onTriggered: toastBox.opacity = 0 }
    }

    // ------------------------------------------------------------ root switcher
    Loader {
        anchors.fill: parent
        sourceComponent: !online ? downPage : !loggedIn ? loginPage : appPage
    }

    Component {
        id: appPage
        StackView {
            id: stack
            initialItem: homePage
            Component.onCompleted: win.stack = stack
            pushEnter: Transition { ParallelAnimation {
                NumberAnimation { property: "x"; from: stack.width * 0.25; to: 0; duration: 220; easing.type: Easing.OutCubic }
                NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 180 } } }
            pushExit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 150 } }
            popEnter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 180 } }
            popExit: Transition { ParallelAnimation {
                NumberAnimation { property: "x"; from: 0; to: stack.width * 0.25; duration: 200; easing.type: Easing.InCubic }
                NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 180 } } }
        }
    }
    property var stack: null

    // ------------------------------------------------------------ service down
    Component {
        id: downPage
        Item {
            Column {
                anchors.centerIn: parent
                width: parent.width - 64
                spacing: 16
                Image { anchors.horizontalCenter: parent.horizontalCenter; width: 72; height: 72; sourceSize: Qt.size(144, 144)
                        fillMode: Image.PreserveAspectFit
                        source: "image://svg/logo-x/64748b" }
                Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: "Can't reach mvpn"; color: th.text
                       font.pixelSize: 20; font.weight: Font.DemiBold }
                Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; color: th.muted
                       font.pixelSize: 13; text: downMsg + "\nIt starts automatically with your computer. If this keeps showing, run the installer again." }
            }
        }
    }

    // ------------------------------------------------------------ login
    Component {
        id: loginPage
        Item {
            id: lp
            property bool working: false
            property string err: ""
            property bool reveal: false
            function digits() { return acct.text.replace(/\D/g, "") }
            function submit() {
                var d = digits()
                if (d.length !== 16) { err = "Your account number has 16 digits."; return }
                working = true; err = ""
                rpc("login", { account: d }, function (r) {
                    working = false
                    if (r.ok) { acct.text = ""; return }
                    var out = r.out || "Login failed"
                    if (out.indexOf("MAX_DEVICES") >= 0) { devicesPopup.openFor(d, true); err = "This account already has 5 devices."; return }
                    var lines = out.split("\n"); err = lines[lines.length - 1]
                })
            }
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 28
                spacing: 0
                Item { Layout.fillHeight: true }
                Image { Layout.alignment: Qt.AlignHCenter; Layout.preferredWidth: 76; Layout.preferredHeight: 76
                        sourceSize: Qt.size(152, 152); source: "image://svg/logo-ok/22c55e" }
                Text { Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 20; text: "Welcome to mvpn"; color: th.text
                       font.pixelSize: 24; font.weight: Font.DemiBold }
                Text { Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 6; text: "Log in with your Mullvad account number"
                       color: th.muted; font.pixelSize: 14 }
                TextField {
                    id: acct
                    Layout.fillWidth: true
                    Layout.topMargin: 28
                    height: 54
                    implicitHeight: 54
                    horizontalAlignment: Text.AlignHCenter
                    color: th.text
                    font.pixelSize: 20
                    font.letterSpacing: 2
                    placeholderText: "0000 0000 0000 0000"
                    placeholderTextColor: th.faint
                    echoMode: lp.reveal ? TextInput.Normal : TextInput.Password
                    inputMethodHints: Qt.ImhDigitsOnly
                    maximumLength: 19
                    onTextEdited: {
                        var d = text.replace(/\D/g, "").slice(0, 16)
                        var f = d.replace(/(\d{4})(?=\d)/g, "$1 ")
                        if (f !== text) text = f
                        lp.err = ""
                    }
                    onAccepted: lp.submit()
                    background: Rectangle { radius: 14; color: th.surface; border.width: 1
                                            border.color: lp.err !== "" ? th.red : acct.activeFocus ? th.green : th.border }
                    IconButton { icon: lp.reveal ? "eye-off" : "eye"; anchors.right: parent.right; anchors.rightMargin: 8
                                 anchors.verticalCenter: parent.verticalCenter; onClicked: lp.reveal = !lp.reveal }
                }
                Text { Layout.fillWidth: true; Layout.topMargin: 10; visible: lp.err !== ""; text: lp.err; color: th.red
                       font.pixelSize: 13; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap }
                Pill { Layout.fillWidth: true; Layout.topMargin: 18; text: lp.working ? "Logging in" : "Log in"
                       loading: lp.working; onClicked: lp.submit() }
                Item { Layout.fillHeight: true }
                Pill { Layout.fillWidth: true; kind: "ghost"; h: 46; icon: "external"; text: "Create a Mullvad account"
                       onClicked: backend.openUrl("https://mullvad.net/account/create") }
            }
        }
    }

    // ------------------------------------------------------------ home
    Component {
        id: homePage
        Item {
            readonly property bool conn: st && st.connected
            Flickable {
                anchors.fill: parent
                contentHeight: hcol.implicitHeight + 24
                boundsBehavior: Flickable.StopAtBounds
                clip: true
                ColumnLayout {
                    id: hcol
                    width: parent.width
                    spacing: 0
                    // top bar
                    Item {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 60
                        Row {
                            anchors.left: parent.left; anchors.leftMargin: 20; anchors.verticalCenter: parent.verticalCenter
                            spacing: 10
                            Image { width: 26; height: 26; sourceSize: Qt.size(52, 52); source: "image://svg/logo-ok/22c55e" }
                            Text { text: "mvpn"; color: th.text; font.pixelSize: 18; font.weight: Font.Bold; anchors.verticalCenter: parent.verticalCenter }
                        }
                        Row {
                            anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter
                            IconButton { icon: "split"; tip: "Split tunneling"; onClicked: win.stack.push(splitPage) }
                            IconButton { icon: "sliders"; tip: "Settings"; onClicked: win.stack.push(settingsPage) }
                        }
                    }

                    // hero
                    Item {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 210
                        Item {
                            id: orb
                            anchors.centerIn: parent
                            width: 220; height: 220
                            Rectangle {   // soft glow
                                anchors.centerIn: parent
                                width: 210; height: 210; radius: 105
                                color: alpha(stateColor, 0.07)
                                Behavior on color { ColorAnimation { duration: 400 } }
                                SequentialAnimation on scale {
                                    running: vstate === "secure"; loops: Animation.Infinite
                                    NumberAnimation { to: 1.06; duration: 2200; easing.type: Easing.InOutSine }
                                    NumberAnimation { to: 1.0; duration: 2200; easing.type: Easing.InOutSine }
                                }
                            }
                            Repeater {   // expanding rings while connecting
                                model: 2
                                Rectangle {
                                    anchors.centerIn: parent
                                    width: 140; height: 140; radius: 70
                                    color: "transparent"
                                    border.color: stateColor
                                    border.width: 2
                                    opacity: 0
                                    visible: vstate === "connecting"
                                    SequentialAnimation on scale {
                                        running: vstate === "connecting"; loops: Animation.Infinite
                                        PauseAnimation { duration: index * 700 }
                                        ParallelAnimation {
                                            NumberAnimation { from: 1; to: 1.55; duration: 1400; easing.type: Easing.OutCubic }
                                        }
                                    }
                                    SequentialAnimation on opacity {
                                        running: vstate === "connecting"; loops: Animation.Infinite
                                        PauseAnimation { duration: index * 700 }
                                        NumberAnimation { from: 0.6; to: 0; duration: 1400 }
                                    }
                                }
                            }
                            Rectangle {
                                anchors.centerIn: parent
                                width: 150; height: 150; radius: 75
                                color: alpha(stateColor, 0.12)
                                border.color: alpha(stateColor, 0.35)
                                border.width: 1
                                Behavior on color { ColorAnimation { duration: 400 } }
                                Rectangle {
                                    anchors.centerIn: parent
                                    width: 104; height: 104; radius: 52
                                    color: alpha(stateColor, 0.18)
                                    Behavior on color { ColorAnimation { duration: 400 } }
                                    Icon {
                                        anchors.centerIn: parent
                                        width: 52; height: 52
                                        tint: stateColor
                                        name: vstate === "secure" ? "shield-check" : vstate === "blocked" ? "lock"
                                            : vstate === "connecting" ? "shield" : "shield-off"
                                    }
                                }
                            }
                        }
                    }

                    Text {
                        Layout.alignment: Qt.AlignHCenter
                        text: vstate === "secure" ? "Protected" : vstate === "connecting"
                              ? (busyOp === "connect" && !(st && st.connected) ? "Connecting" : "Securing connection")
                              : vstate === "blocked" ? "Internet blocked" : "Not protected"
                        color: stateColor
                        font.pixelSize: 26
                        font.weight: Font.Bold
                        Behavior on color { ColorAnimation { duration: 300 } }
                    }
                    Text {
                        Layout.alignment: Qt.AlignHCenter
                        Layout.topMargin: 6
                        Layout.maximumWidth: win.width - 48
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.WordWrap
                        color: th.muted
                        font.pixelSize: 13
                        text: {
                            if (vstate === "secure") {
                                var ex = st.exit
                                if (ex && ex.ip) return "Exit IP " + ex.ip + (ex.mullvad_exit_ip ? "  ·  verified Mullvad" : "  ·  NOT a Mullvad IP")
                                return "Checking exit IP..."
                            }
                            if (vstate === "blocked") return "Lockdown mode blocks traffic until you connect"
                            if (vstate === "unsecured") return "Your real IP address is visible"
                            return "Establishing a secure tunnel"
                        }
                    }

                    // location card
                    Card {
                        Layout.fillWidth: true
                        Layout.leftMargin: 18; Layout.rightMargin: 18; Layout.topMargin: 24
                        Layout.preferredHeight: 76
                        color: lm.containsMouse ? th.hover : th.surface
                        Behavior on color { ColorAnimation { duration: 120 } }
                        readonly property var rel: conn ? st.relay : null
                        readonly property var nf: names[curFilter]
                        Rectangle {
                            x: 16; anchors.verticalCenter: parent.verticalCenter
                            width: 44; height: 44; radius: 12; color: th.surface2; border.color: th.border
                            Text { visible: !!(parent.parent.rel || parent.parent.nf); anchors.centerIn: parent; color: th.text
                                   font.pixelSize: 13; font.weight: Font.Bold
                                   text: parent.parent.rel ? parent.parent.rel.hostname.split("-")[0].toUpperCase()
                                       : parent.parent.nf ? parent.parent.nf.code : "" }
                            Icon { visible: !parent.parent.rel && !parent.parent.nf; anchors.centerIn: parent; name: "globe"; tint: th.muted }
                        }
                        Column {
                            x: 74; anchors.verticalCenter: parent.verticalCenter
                            width: parent.width - 74 - 120
                            spacing: 3
                            Text {
                                width: parent.width; elide: Text.ElideRight
                                color: th.text; font.pixelSize: 16; font.weight: Font.DemiBold
                                text: parent.parent.rel ? parent.parent.rel.location.split(", ")[0]
                                    : parent.parent.nf ? parent.parent.nf.title : "Any location"
                            }
                            Text {
                                width: parent.width; elide: Text.ElideRight
                                color: th.muted; font.pixelSize: 12
                                text: parent.parent.rel ? (parent.parent.rel.location.split(", ").slice(1).join(", ") + "  ·  " + parent.parent.rel.hostname)
                                    : parent.parent.nf ? (parent.parent.nf.kind === "country" ? "Any city" : parent.parent.nf.sub)
                                    : "Random server worldwide"
                            }
                        }
                        Row {
                            anchors.right: parent.right; anchors.rightMargin: 14; anchors.verticalCenter: parent.verticalCenter
                            spacing: 10
                            MsChip { ms: conn && st.relay ? latency[st.relay.hostname.split("-").slice(0, 2).join("-")] : filterMs(curFilter)
                                     anchors.verticalCenter: parent.verticalCenter }
                            Icon { name: "chevron-right"; tint: th.faint; anchors.verticalCenter: parent.verticalCenter }
                        }
                        MouseArea { id: lm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: win.stack.push(locationsPage) }
                    }

                    // stats
                    RowLayout {
                        visible: conn
                        Layout.fillWidth: true
                        Layout.leftMargin: 18; Layout.rightMargin: 18; Layout.topMargin: 10
                        spacing: 10
                        Repeater {
                            model: [
                                { icon: "down", label: "Download", value: st ? fmtBytes(st.rx || 0) : "" },
                                { icon: "up", label: "Upload", value: st ? fmtBytes(st.tx || 0) : "" },
                                { icon: "clock", label: "Connected", value: st && st.since ? fmtDur(st.now - st.since) : "-" }
                            ]
                            Card {
                                Layout.fillWidth: true
                                Layout.preferredHeight: 62
                                Column {
                                    anchors.left: parent.left; anchors.leftMargin: 14; anchors.verticalCenter: parent.verticalCenter
                                    spacing: 4
                                    Row { spacing: 6
                                        Icon { name: modelData.icon; width: 14; height: 14; tint: th.faint; anchors.verticalCenter: parent.verticalCenter }
                                        Text { text: modelData.label; color: th.faint; font.pixelSize: 11 } }
                                    Text { text: modelData.value; color: th.text; font.pixelSize: 15; font.weight: Font.DemiBold }
                                }
                            }
                        }
                    }

                    // main button
                    Pill {
                        Layout.fillWidth: true
                        Layout.leftMargin: 18; Layout.rightMargin: 18; Layout.topMargin: 20
                        h: 56
                        kind: conn ? "danger" : "primary"
                        icon: "power"
                        loading: busy && (busyOp === "connect" || busyOp === "disconnect")
                        text: busyOp === "disconnect" ? "Disconnecting" : busyOp === "connect" ? (conn ? "Switching" : "Connecting")
                              : conn ? "Disconnect" : "Connect"
                        onClicked: conn ? act("disconnect", {}) : connectTo(curFilter)
                    }
                    Pill {
                        visible: conn
                        Layout.alignment: Qt.AlignHCenter
                        Layout.topMargin: 8
                        h: 40
                        kind: "ghost"
                        icon: "refresh"
                        text: "New server"
                        enabled2: !busy
                        onClicked: connectTo(curFilter)
                    }

                    // quick settings
                    Card {
                        Layout.fillWidth: true
                        Layout.leftMargin: 18; Layout.rightMargin: 18; Layout.topMargin: 20
                        Layout.preferredHeight: qcol.implicitHeight
                        Column {
                            id: qcol
                            width: parent.width
                            ActionRow {
                                icon: "split"
                                title: "Split tunneling"
                                desc: {
                                    if (!st) return ""
                                    var n = st.apps[st.mode].length
                                    return (st.mode === "exclude" ? "Bypass VPN: " : "Only via VPN: ") + n + (n === 1 ? " app" : " apps")
                                }
                                onClicked: win.stack.push(splitPage)
                            }
                            Divider {}
                            SettingRow { icon: "lock"; title: "Lockdown mode"; desc: "Block internet when the VPN is off"
                                         checked: st ? st.lockdown : false; onToggled: function (on) { setOpt("lockdown", on) } }
                            Divider {}
                            SettingRow { icon: "lan"; title: "Local network"; desc: "Printers, NAS, casting"
                                         checked: st ? st.lan : true; onToggled: function (on) { setOpt("lan", on) } }
                        }
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------ locations
    Component {
        id: locationsPage
        Item {
            id: lpg
            property var expanded: ({})
            property string q: search.text.trim().toLowerCase()
            property string sortMode: "az"
            function toggleExp(k) { var e = Object.assign({}, expanded); e[k] = !e[k]; expanded = e }
            function choose(f) { connectTo(f); win.stack.pop() }
            function rowFor(f, section) {
                var n = names[f]
                if (!n) return null
                return { type: n.kind, key: f, title: n.title, sub: n.kind === "country" ? "" : n.sub, code: n.code,
                         level: 0, ms: filterMs(f), section: section, expandable: false }
            }
            property var rows: []
            property alias listView: lv
            // Rebuild the list explicitly so the scroll position survives updates
            function rebuild(keep) {
                var y = lv.contentY
                rows = compute()
                if (!keep) { lv.positionViewAtBeginning(); return }
                lv.forceLayout()
                lv.contentY = Math.max(lv.originY, Math.min(y, lv.originY + lv.contentHeight - lv.height))
            }
            onQChanged: rebuild(false)
            onSortModeChanged: rebuild(false)
            onExpandedChanged: rebuild(true)
            Component.onCompleted: rebuild(false)
            Connections {
                target: win
                function onLatencyChanged() { lpg.rebuild(true) }
                function onTreeChanged() { lpg.rebuild(true) }
                function onPrefsChanged() { lpg.rebuild(true) }
            }
            function compute() {
                var out = [], i, j, k, c, ct
                var t = tree, lat = latency, ex = expanded, favs = prefs.favs, rec = prefs.recents, nm = names
                if (q !== "") {
                    for (i = 0; i < t.length; i++) {
                        c = t[i]
                        if (c.name.toLowerCase().indexOf(q) >= 0 || c.code === q)
                            out.push({ type: "country", key: c.code, title: c.name, sub: c.cities.length + (c.cities.length === 1 ? " city" : " cities"),
                                       code: c.code.toUpperCase(), level: 0, ms: countryMs(c), section: "Countries", expandable: false })
                    }
                    for (i = 0; i < t.length; i++) for (j = 0; j < t[i].cities.length; j++) {
                        ct = t[i].cities[j]
                        if (ct.name.toLowerCase().indexOf(q) >= 0 || ct.code.indexOf(q) === 0)
                            out.push({ type: "city", key: ct.code, title: ct.name, sub: t[i].name, code: t[i].code.toUpperCase(),
                                       level: 0, ms: lat[ct.code], section: "Cities", expandable: false })
                    }
                    var nrel = 0
                    for (i = 0; i < t.length && nrel < 40; i++) for (j = 0; j < t[i].cities.length; j++)
                        for (k = 0; k < t[i].cities[j].relays.length; k++) {
                            var h = t[i].cities[j].relays[k]
                            if (h.indexOf(q) >= 0 && nrel < 40) {
                                nrel++
                                out.push({ type: "relay", key: h, title: h, sub: t[i].cities[j].name + ", " + t[i].name,
                                           code: t[i].code.toUpperCase(), level: 0, ms: lat[t[i].cities[j].code], section: "Servers", expandable: false })
                            }
                        }
                    return withHeaders(out)
                }
                var r
                for (i = 0; i < favs.length; i++) { r = rowFor(favs[i], "Favourites"); if (r) out.push(r) }
                for (i = 0; i < rec.length; i++) { if (favs.indexOf(rec[i]) >= 0) continue; r = rowFor(rec[i], "Recent"); if (r) out.push(r) }
                var list = t.slice()
                if (sortMode === "fast") list.sort(function (a, b) {
                    var ma = countryMs(a), mb = countryMs(b)
                    if (ma === undefined) return 1
                    if (mb === undefined) return -1
                    return ma - mb })
                for (i = 0; i < list.length; i++) {
                    c = list[i]
                    out.push({ type: "country", key: c.code, title: c.name,
                               sub: c.cities.length + (c.cities.length === 1 ? " city" : " cities") + "  ·  " + c.count + " servers",
                               code: c.code.toUpperCase(), level: 0, ms: countryMs(c), section: "All locations", expandable: true, open: !!ex[c.code] })
                    if (!ex[c.code]) continue
                    for (j = 0; j < c.cities.length; j++) {
                        ct = c.cities[j]
                        out.push({ type: "city", key: ct.code, title: ct.name, sub: ct.relays.length + (ct.relays.length === 1 ? " server" : " servers"),
                                   code: "", level: 1, ms: lat[ct.code], section: "All locations", expandable: true, open: !!ex[ct.code] })
                        if (!ex[ct.code]) continue
                        for (k = 0; k < ct.relays.length; k++)
                            out.push({ type: "relay", key: ct.relays[k], title: ct.relays[k], sub: "", code: "", level: 2,
                                       ms: lat[ct.code], section: "All locations", expandable: false })
                    }
                }
                return withHeaders(out)
            }
            function withHeaders(out) {
                var res = [], last = ""
                for (var i = 0; i < out.length; i++) {
                    if (out[i].section !== last) { last = out[i].section; res.push({ type: "header", title: last, key: "#" + last, level: 0, sub: "", code: "" }) }
                    res.push(out[i])
                }
                return res
            }

            ColumnLayout {
                anchors.fill: parent
                spacing: 0
                Header {
                    title: "Choose location"
                    Spinner { visible: latencyLoading; tint: th.muted; width: 18; height: 18; anchors.verticalCenter: parent.verticalCenter }
                    IconButton { icon: "refresh"; tip: "Test ping again"; visible: !latencyLoading
                                 onClicked: { latencyLoading = true; rpc("latency", { force: true }, function (r) { latencyLoading = false; if (r.ok) latency = r.data }) } }
                }
                SearchField {
                    id: search
                    Layout.fillWidth: true
                    Layout.leftMargin: 18; Layout.rightMargin: 18
                    placeholderText: "Search country, city or server"
                }
                // quick picks
                RowLayout {
                    visible: lpg.q === ""
                    Layout.fillWidth: true
                    Layout.leftMargin: 18; Layout.rightMargin: 18; Layout.topMargin: 12
                    spacing: 10
                    Repeater {
                        model: [
                            { k: "fast", icon: "bolt", title: "Fastest", sub: latencyLoading ? "Measuring..." : (fastest() ? names[fastest()] ? names[fastest()].title + "  ·  " + latency[fastest()] + " ms" : "" : "No ping data"), f: fastest() },
                            { k: "any", icon: "globe", title: "Anywhere", sub: "Random server", f: "" }
                        ]
                        Card {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 66
                            color: qm.containsMouse ? th.hover : th.surface
                            border.color: (modelData.k === "any" && curFilter === "") ? th.green : th.border
                            Rectangle { x: 12; anchors.verticalCenter: parent.verticalCenter; width: 36; height: 36; radius: 10
                                        color: modelData.k === "fast" ? alpha(th.amber, 0.15) : alpha(th.blue, 0.15)
                                        Icon { anchors.centerIn: parent; name: modelData.icon; width: 18; height: 18
                                               tint: modelData.k === "fast" ? th.amber : th.blue } }
                            Column { x: 58; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 66; spacing: 2
                                Text { text: modelData.title; color: th.text; font.pixelSize: 14; font.weight: Font.DemiBold }
                                Text { text: modelData.sub; color: th.muted; font.pixelSize: 11; elide: Text.ElideRight; width: parent.width } }
                            MouseArea { id: qm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                        enabled: modelData.k === "any" || modelData.f !== ""
                                        onClicked: lpg.choose(modelData.f) }
                        }
                    }
                }
                RowLayout {
                    visible: lpg.q === ""
                    Layout.fillWidth: true
                    Layout.leftMargin: 20; Layout.rightMargin: 18; Layout.topMargin: 14
                    Text { text: tree.length + " countries"; color: th.faint; font.pixelSize: 12 }
                    Item { Layout.fillWidth: true }
                    Rectangle {
                        width: 150; height: 30; radius: 15; color: th.surface; border.color: th.border
                        Row {
                            anchors.fill: parent; anchors.margins: 3
                            Repeater {
                                model: [{ k: "az", t: "A-Z" }, { k: "fast", t: "Fastest" }]
                                Rectangle {
                                    width: (150 - 6) / 2; height: 24; radius: 12
                                    color: lpg.sortMode === modelData.k ? th.hover : "transparent"
                                    Text { anchors.centerIn: parent; text: modelData.t; font.pixelSize: 12
                                           color: lpg.sortMode === modelData.k ? th.text : th.muted }
                                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: lpg.sortMode = modelData.k }
                                }
                            }
                        }
                    }
                }

                ListView {
                    id: lv
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.topMargin: 6
                    clip: true
                    model: lpg.rows
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                    delegate: Rectangle {
                        id: rowItem
                        required property var modelData
                        readonly property var m: modelData
                        readonly property bool hdr: m.type === "header"
                        readonly property bool sel: !hdr && m.key === curFilter
                        width: lv.width
                        height: hdr ? 38 : m.level === 2 ? 44 : m.level === 1 ? 52 : 60
                        color: !hdr && rm.containsMouse ? th.hover : "transparent"
                        SectionLabel { visible: rowItem.hdr; text: rowItem.m.title; x: 22; anchors.bottom: parent.bottom; anchors.bottomMargin: 8 }
                        Rectangle { visible: rowItem.sel; width: 3; height: parent.height - 18; radius: 2; color: th.green
                                    anchors.verticalCenter: parent.verticalCenter; x: 8 }
                        Item {
                            id: lead
                            visible: !rowItem.hdr
                            x: 18 + rowItem.m.level * 22
                            width: 38; height: parent.height
                            CodeBadge { visible: rowItem.m.type === "country" || rowItem.m.level === 0 && rowItem.m.code !== ""
                                        code: rowItem.m.code; anchors.verticalCenter: parent.verticalCenter }
                            Icon { visible: !(rowItem.m.type === "country" || rowItem.m.level === 0 && rowItem.m.code !== "")
                                   name: rowItem.m.type === "relay" ? "server" : "pin"; width: 16; height: 16; tint: th.faint
                                   anchors.verticalCenter: parent.verticalCenter; x: 4 }
                        }
                        Column {
                            visible: !rowItem.hdr
                            anchors.left: lead.right; anchors.leftMargin: 12
                            anchors.right: trail.left; anchors.rightMargin: 8
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 2
                            Text { text: rowItem.m.title; color: rowItem.sel ? th.green : th.text; width: parent.width; elide: Text.ElideRight
                                   font.pixelSize: rowItem.m.level === 2 ? 13 : 15
                                   font.weight: rowItem.m.level === 0 ? Font.DemiBold : Font.Normal }
                            Text { visible: rowItem.m.sub !== ""; text: rowItem.m.sub; color: th.faint; font.pixelSize: 12
                                   width: parent.width; elide: Text.ElideRight }
                        }
                        Row {
                            id: trail
                            visible: !rowItem.hdr
                            anchors.right: parent.right; anchors.rightMargin: 10
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 2
                            MsChip { ms: rowItem.m.ms; anchors.verticalCenter: parent.verticalCenter; rightPadding: 6 }
                            Icon { visible: rowItem.sel; name: "check"; tint: th.green; width: 18; height: 18; anchors.verticalCenter: parent.verticalCenter }
                            IconButton { visible: rowItem.m.type !== "relay" || rowItem.m.level === 0
                                         icon: isFav(rowItem.m.key) ? "star-filled" : "star"; size: 32
                                         tint: isFav(rowItem.m.key) ? th.amber : th.faint
                                         tip: isFav(rowItem.m.key) ? "Remove favourite" : "Add to favourites"
                                         onClicked: toggleFav(rowItem.m.key) }
                            IconButton { visible: !!rowItem.m.expandable; size: 32; icon: rowItem.m.open ? "chevron-down" : "chevron-right"
                                         tint: th.muted; tip: rowItem.m.open ? "Collapse" : "Show cities and servers"
                                         onClicked: lpg.toggleExp(rowItem.m.key) }
                        }
                        MouseArea { id: rm; anchors.fill: parent; z: -1; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    enabled: !rowItem.hdr
                                    onClicked: lpg.choose(rowItem.m.key) }
                    }
                    footer: Item { width: lv.width; height: 24 }
                    Text {
                        visible: lv.count === 0
                        anchors.centerIn: parent
                        color: th.muted; font.pixelSize: 14
                        text: relaysLoading ? "Loading servers..." : lpg.q !== "" ? "No matches" : "No servers loaded"
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------ split tunneling
    Component {
        id: splitPage
        Item {
            id: sp
            readonly property string mode: st ? st.mode : "exclude"
            readonly property var entries: appsByMode[mode] || []
            property var test: null
            property bool testing: false
            function info(e) {
                var a = appByTarget[e]
                if (a) return { name: a.name, icon: "image://appicon/" + encodeURIComponent(a.icon), sub: e.indexOf("flatpak:") === 0 ? "Flatpak" : e }
                if (e.charAt(e.length - 1) === "/") return { name: e.split("/").filter(function (x) { return x }).pop() || e, icon: "", glyph: "folder", sub: "Folder  ·  " + e }
                if (e.indexOf("flatpak:") === 0) return { name: e.slice(8).split(".").pop(), icon: "", glyph: "app", sub: "Flatpak  ·  " + e.slice(8) }
                return { name: e.split("/").pop(), icon: "", glyph: "file", sub: e }
            }
            function runTest() {
                testing = true; test = null
                rpc("split_test", {}, function (r) { testing = false; if (r.ok) test = r.data; else toast(r.out, true) })
            }
            ColumnLayout {
                anchors.fill: parent
                spacing: 0
                Header { title: "Split tunneling" }
                Flickable {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    contentHeight: scol.implicitHeight + 30
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar {}
                    ColumnLayout {
                        id: scol
                        width: parent.width
                        spacing: 0
                        Rectangle {
                            visible: st && !st.splitd
                            Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; Layout.bottomMargin: 12
                            Layout.preferredHeight: 48; radius: 12; color: alpha(th.amber, 0.12); border.color: alpha(th.amber, 0.4)
                            Row { anchors.centerIn: parent; spacing: 8
                                Icon { name: "alert"; tint: th.amber; width: 16; height: 16 }
                                Text { text: "App watcher not running, app rules won't apply"; color: th.amber; font.pixelSize: 12 } }
                        }
                        // mode segmented
                        Rectangle {
                            Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18
                            Layout.preferredHeight: 48; radius: 14; color: th.surface; border.color: th.border
                            Row {
                                anchors.fill: parent; anchors.margins: 4
                                Repeater {
                                    model: [{ k: "exclude", t: "Bypass VPN" }, { k: "include", t: "Only via VPN" }]
                                    Rectangle {
                                        width: (parent.width) / 2; height: 40; radius: 11
                                        color: sp.mode === modelData.k ? th.hover : "transparent"
                                        border.color: sp.mode === modelData.k ? th.border : "transparent"
                                        Behavior on color { ColorAnimation { duration: 140 } }
                                        Text { anchors.centerIn: parent; text: modelData.t; font.pixelSize: 14; font.weight: Font.DemiBold
                                               color: sp.mode === modelData.k ? th.text : th.muted }
                                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; enabled: !busy
                                                    onClicked: if (sp.mode !== modelData.k) setOpt("mode", modelData.k) }
                                    }
                                }
                            }
                        }
                        Text {
                            Layout.fillWidth: true; Layout.leftMargin: 22; Layout.rightMargin: 22; Layout.topMargin: 10
                            wrapMode: Text.WordWrap; color: th.muted; font.pixelSize: 12; lineHeight: 1.2
                            text: sp.mode === "exclude"
                                  ? "Everything is protected by the VPN except the apps below. Changes apply instantly; running apps reconnect on their own."
                                  : "Only the apps below use the VPN. Everything else uses your normal connection."
                        }

                        SectionLabel { text: sp.mode === "exclude" ? "Apps that bypass the VPN" : "Apps that use the VPN"
                                       Layout.leftMargin: 22; Layout.topMargin: 22; Layout.bottomMargin: 8 }
                        Card {
                            Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18
                            Layout.preferredHeight: acol.implicitHeight + 8
                            Column {
                                id: acol
                                width: parent.width
                                topPadding: 4
                                Item {
                                    visible: sp.entries.length === 0
                                    width: parent.width; height: 96
                                    Column { anchors.centerIn: parent; spacing: 8
                                        Icon { anchors.horizontalCenter: parent.horizontalCenter; name: "app"; tint: th.faint; width: 28; height: 28 }
                                        Text { text: "No apps yet"; color: th.muted; font.pixelSize: 13; anchors.horizontalCenter: parent.horizontalCenter } }
                                }
                                Repeater {
                                    model: sp.entries
                                    Rectangle {
                                        id: ar2
                                        required property string modelData
                                        readonly property var inf: sp.info(modelData)
                                        readonly property int running: activeEntries[modelData] || 0
                                        width: acol.width; height: 60; radius: th.radius
                                        color: hm.containsMouse ? th.hover : "transparent"
                                        MouseArea { id: hm; anchors.fill: parent; hoverEnabled: true }
                                        Item {
                                            x: 14; width: 36; height: 36; anchors.verticalCenter: parent.verticalCenter
                                            Image { anchors.fill: parent; visible: ar2.inf.icon !== ""; source: ar2.inf.icon
                                                    sourceSize: Qt.size(72, 72); fillMode: Image.PreserveAspectFit }
                                            Rectangle { anchors.fill: parent; visible: ar2.inf.icon === ""; radius: 10; color: th.surface2
                                                        Icon { anchors.centerIn: parent; name: ar2.inf.glyph || "app"; tint: th.muted; width: 18; height: 18 } }
                                        }
                                        Column {
                                            x: 62; anchors.verticalCenter: parent.verticalCenter
                                            width: parent.width - 62 - 120
                                            spacing: 3
                                            Text { text: ar2.inf.name; color: th.text; font.pixelSize: 14; font.weight: Font.Medium; elide: Text.ElideRight; width: parent.width }
                                            Text { text: ar2.inf.sub; color: th.faint; font.pixelSize: 11; elide: Text.ElideMiddle; width: parent.width }
                                        }
                                        Row {
                                            anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter
                                            spacing: 6
                                            Rectangle {
                                                visible: ar2.running > 0
                                                anchors.verticalCenter: parent.verticalCenter
                                                height: 22; width: rl.implicitWidth + 16; radius: 11
                                                color: alpha(th.green, 0.14)
                                                Row { id: rl; anchors.centerIn: parent; spacing: 5
                                                    Rectangle { width: 6; height: 6; radius: 3; color: th.green; anchors.verticalCenter: parent.verticalCenter
                                                        SequentialAnimation on opacity { loops: Animation.Infinite
                                                            NumberAnimation { to: 0.3; duration: 900 } NumberAnimation { to: 1; duration: 900 } } }
                                                    Text { text: "Active"; color: th.green; font.pixelSize: 11; font.weight: Font.DemiBold } }
                                            }
                                            IconButton { icon: "trash"; size: 34; tint: th.faint; tip: "Remove"
                                                         onClicked: act("app_del", { value: ar2.modelData }, ar2.inf.name + " removed") }
                                        }
                                    }
                                }
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; Layout.topMargin: 10
                            spacing: 8
                            Pill { Layout.fillWidth: true; h: 44; kind: "subtle"; icon: "plus"; text: "Add apps"; onClicked: appPicker.open() }
                            Pill { h: 44; kind: "subtle"; icon: "file"; text: "File"
                                   onClicked: { var f = backend.pickFile(); if (f) act("app_add", { value: f }, "Added") } }
                            Pill { h: 44; kind: "subtle"; icon: "folder"; text: "Folder"
                                   onClicked: { var d = backend.pickFolder(); if (d) act("app_add", { value: d }, "Added") } }
                        }

                        // test
                        Card {
                            Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; Layout.topMargin: 14
                            Layout.preferredHeight: tcol.implicitHeight + 24
                            Column {
                                id: tcol
                                x: 16; y: 12; width: parent.width - 32; spacing: 10
                                RowLayout {
                                    width: parent.width
                                    Column { Layout.fillWidth: true; spacing: 2
                                        Text { text: "Check it works"; color: th.text; font.pixelSize: 14; font.weight: Font.Medium }
                                        Text { text: "Compares the IP your listed apps use with everything else"; color: th.muted; font.pixelSize: 12
                                               wrapMode: Text.WordWrap; width: parent.width } }
                                    Pill { h: 36; kind: "ghost"; text: "Test"; loading: sp.testing; onClicked: sp.runTest() }
                                }
                                Column {
                                    visible: sp.test !== null
                                    width: parent.width; spacing: 6
                                    readonly property bool good: sp.test ? (sp.test.listed.mullvad === (sp.test.mode === "include") && sp.test.normal.mullvad === (sp.test.mode !== "include")) : false
                                    Row { spacing: 8
                                        Icon { name: parent.parent.good ? "check-circle" : "alert"; tint: parent.parent.good ? th.green : th.red; width: 18; height: 18 }
                                        Text { text: parent.parent.good ? "Split tunneling is working" : "Not working as expected"; font.pixelSize: 13; font.weight: Font.DemiBold
                                               color: parent.parent.good ? th.green : th.red } }
                                    Text { color: th.muted; font.pixelSize: 12; text: sp.test ? "Listed apps:  " + (sp.test.listed.ip || "no internet") + (sp.test.listed.mullvad ? "  (VPN)" : "  (direct)") : "" }
                                    Text { color: th.muted; font.pixelSize: 12; text: sp.test ? "Other apps:   " + (sp.test.normal.ip || "no internet") + (sp.test.normal.mullvad ? "  (VPN)" : "  (direct)") : "" }
                                }
                            }
                        }

                        // bypass sites
                        SectionLabel { visible: sp.mode === "exclude"; text: "Websites & IPs that bypass the VPN"
                                       Layout.leftMargin: 22; Layout.topMargin: 24; Layout.bottomMargin: 8 }
                        Card {
                            visible: sp.mode === "exclude"
                            Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18
                            Layout.preferredHeight: bcol.implicitHeight + 24
                            Column {
                                id: bcol
                                x: 12; y: 12; width: parent.width - 24; spacing: 10
                                RowLayout {
                                    width: parent.width; spacing: 8
                                    TextField {
                                        id: ipEdit
                                        Layout.fillWidth: true
                                        implicitHeight: 40
                                        color: th.text; placeholderText: "example.com or 192.168.5.0/24"; placeholderTextColor: th.faint
                                        font.pixelSize: 13; leftPadding: 12; selectByMouse: true
                                        background: Rectangle { radius: 10; color: th.surface2; border.color: ipEdit.activeFocus ? th.green : th.border }
                                        onAccepted: addBtn.clicked()
                                    }
                                    Pill { id: addBtn; h: 40; kind: "subtle"; icon: "plus"; text: "Add"
                                           onClicked: { var v = ipEdit.text.trim(); if (v) act("split_add", { value: v }, "Added", function (r) { if (r.ok) ipEdit.text = "" }) } }
                                }
                                Flow {
                                    width: parent.width; spacing: 8
                                    Repeater {
                                        model: splitList
                                        Rectangle {
                                            required property string modelData
                                            height: 30; width: chipT.implicitWidth + 40; radius: 15; color: th.surface2; border.color: th.border
                                            Text { id: chipT; text: parent.modelData; color: th.text; font.pixelSize: 12; x: 12; anchors.verticalCenter: parent.verticalCenter }
                                            IconButton { icon: "x"; size: 22; anchors.right: parent.right; anchors.rightMargin: 4; anchors.verticalCenter: parent.verticalCenter
                                                         onClicked: act("split_del", { value: parent.modelData }) }
                                        }
                                    }
                                }
                                Text { visible: !st || st.split.length === 0; text: "Website names are looked up once and saved as IP addresses."
                                       color: th.faint; font.pixelSize: 11; width: parent.width; wrapMode: Text.WordWrap }
                            }
                        }
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------ settings
    Component {
        id: settingsPage
        Item {
            id: setp
            property bool diagBusy: false
            Component.onCompleted: loadAccount()
            readonly property int days: {
                if (!account || !account.expiry) return -999
                return Math.floor((new Date(account.expiry) - new Date()) / 86400000)
            }
            ColumnLayout {
                anchors.fill: parent
                spacing: 0
                Header { title: "Settings" }
                Flickable {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    contentHeight: setcol.implicitHeight + 30
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar {}
                    ColumnLayout {
                        id: setcol
                        width: parent.width
                        spacing: 0

                        // account card
                        Card {
                            Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18
                            Layout.preferredHeight: accCol.implicitHeight + 32
                            Column {
                                id: accCol
                                x: 16; y: 16; width: parent.width - 32; spacing: 14
                                Row {
                                    spacing: 12
                                    Rectangle { width: 44; height: 44; radius: 22; color: alpha(th.green, 0.14)
                                                Icon { anchors.centerIn: parent; name: "laptop"; tint: th.green } }
                                    Column { anchors.verticalCenter: parent.verticalCenter; spacing: 2
                                        Text { text: st ? st.device : ""; color: th.text; font.pixelSize: 16; font.weight: Font.DemiBold }
                                        Text { text: "This computer"; color: th.muted; font.pixelSize: 12 } }
                                }
                                Column {
                                    width: parent.width; spacing: 8
                                    RowLayout { width: parent.width
                                        Text { text: setp.days === -999 ? "Account time" : setp.days < 0 ? "Account expired" : "Time left"
                                               color: th.muted; font.pixelSize: 12 }
                                        Item { Layout.fillWidth: true }
                                        Text { color: setp.days >= 0 && setp.days < 3 ? th.red : th.text; font.pixelSize: 12; font.weight: Font.DemiBold
                                               text: setp.days === -999 ? "..." : setp.days < 0 ? "0 days"
                                                     : setp.days + (setp.days === 1 ? " day" : " days") + "  ·  until " + new Date(account.expiry).toLocaleDateString(Qt.locale(), "d MMM yyyy") } }
                                    Rectangle { width: parent.width; height: 6; radius: 3; color: th.surface2
                                        Rectangle { height: parent.height; radius: 3
                                                    width: parent.width * Math.max(0.02, Math.min(1, Math.max(0, setp.days) / 31))
                                                    color: setp.days < 3 ? th.red : setp.days < 7 ? th.amber : th.green } }
                                }
                                RowLayout {
                                    width: parent.width; spacing: 8
                                    Pill { Layout.fillWidth: true; h: 38; kind: "subtle"; icon: "plus"; text: "Add time"
                                           onClicked: backend.openUrl("https://mullvad.net/account") }
                                    Pill { Layout.fillWidth: true; h: 38; kind: "subtle"; icon: "laptop"; text: "Devices"
                                           onClicked: devicesPopup.openFor("", false) }
                                }
                            }
                        }

                        SectionLabel { text: "Security"; Layout.leftMargin: 22; Layout.topMargin: 22; Layout.bottomMargin: 8 }
                        Card {
                            Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18
                            Layout.preferredHeight: sec.implicitHeight
                            Column {
                                id: sec; width: parent.width
                                SettingRow { icon: "shield"; title: "Kill switch"; desc: "Always on. If the VPN drops, traffic is blocked instead of leaking."
                                             checked: true; locked: true }
                                Divider {}
                                SettingRow { icon: "lock"; title: "Lockdown mode"; desc: "Also block internet while disconnected and during startup. Apps you bypass still work."
                                             checked: st ? st.lockdown : false; onToggled: function (on) { setOpt("lockdown", on) } }
                                Divider {}
                                SettingRow { icon: "lan"; title: "Local network sharing"; desc: "Reach printers, NAS and casting devices on your network."
                                             checked: st ? st.lan : true; onToggled: function (on) { setOpt("lan", on) } }
                            }
                        }

                        SectionLabel { text: "General"; Layout.leftMargin: 22; Layout.topMargin: 22; Layout.bottomMargin: 8 }
                        Card {
                            Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18
                            Layout.preferredHeight: gen.implicitHeight
                            Column {
                                id: gen; width: parent.width
                                SettingRow { icon: "power"; title: "Connect at startup"; desc: "Connect automatically when the computer starts."
                                             checked: st ? st.autoconnect : false; onToggled: function (on) { setOpt("autoconnect", on) } }
                                Divider {}
                                SettingRow { id: trayRow; icon: "app"; title: "Open in system tray at login"
                                             checked: backend.autostart(); onToggled: function (on) { backend.setAutostart(on); checked = on } }
                            }
                        }

                        SectionLabel { text: "Support"; Layout.leftMargin: 22; Layout.topMargin: 22; Layout.bottomMargin: 8 }
                        Card {
                            Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18
                            Layout.preferredHeight: sup.implicitHeight
                            Column {
                                id: sup; width: parent.width
                                ActionRow { icon: "refresh"; title: "Update server list"; desc: "Download the latest Mullvad servers"
                                            loading: busy && busyOp === "update"
                                            onClicked: act("update", {}, "Server list updated", function () { relays = []; latency = ({}); loadRelays() }) }
                                Divider {}
                                ActionRow { icon: "wrench"; title: "Copy diagnostics"; desc: "For troubleshooting. No account number or keys."
                                            loading: setp.diagBusy
                                            onClicked: {
                                                setp.diagBusy = true
                                                rpc("diagnostics", {}, function (r) {
                                                    setp.diagBusy = false
                                                    if (!r.ok) { toast(r.out, true); return }
                                                    var t = "gui=" + backend.version() + "\n" + r.data
                                                    backend.copyText(t)
                                                    var p = backend.saveText("mvpn-diagnostics.txt", t)
                                                    toast("Copied to clipboard" + (p ? " and saved to " + p : ""), false)
                                                })
                                            } }
                                Divider {}
                                ActionRow { icon: "logout"; title: "Log out"; tint: th.red; desc: "Disconnect and remove this computer from your account"
                                            onClicked: confirmLogout.open() }
                            }
                        }
                        Text { Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 18; text: "mvpn " + backend.version()
                               color: th.faint; font.pixelSize: 11 }
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------ popups
    component Sheet: Popup {
        id: sh
        parent: Overlay.overlay
        modal: true
        dim: true
        width: Math.min(win.width - 24, 440)
        x: (win.width - width) / 2
        y: win.height - height - 12
        padding: 0
        Overlay.modal: Rectangle { color: "#99000000" }
        background: Rectangle { radius: 22; color: th.surface; border.color: th.border }
        onHeightChanged: if (opened) y = win.height - height - 12
        enter: Transition { ParallelAnimation {
            NumberAnimation { property: "y"; from: win.height; to: win.height - sh.height - 12; duration: 260; easing.type: Easing.OutCubic }
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 180 } } }
        exit: Transition { ParallelAnimation {
            NumberAnimation { property: "y"; to: win.height; duration: 200; easing.type: Easing.InCubic }
            NumberAnimation { property: "opacity"; to: 0; duration: 200 } } }
    }

    Sheet {
        id: appPicker
        height: win.height * 0.86
        property var picked: ({})
        property string q: ""
        onOpened: { picked = ({}); pickSearch.text = ""; pickSearch.forceActiveFocus() }
        readonly property var existing: appsByMode[st ? st.mode : "exclude"] || []
        readonly property var list: apps.filter(function (a) {
            return existing.indexOf(a.target) < 0 && (q === "" || a.name.toLowerCase().indexOf(q) >= 0 || a.target.toLowerCase().indexOf(q) >= 0) })
        readonly property int count: Object.keys(picked).filter(function (k) { return picked[k] }).length
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 16
            spacing: 12
            RowLayout {
                Layout.fillWidth: true
                Text { text: "Add apps"; color: th.text; font.pixelSize: 18; font.weight: Font.DemiBold }
                Item { Layout.fillWidth: true }
                IconButton { icon: "x"; onClicked: appPicker.close() }
            }
            SearchField { id: pickSearch; Layout.fillWidth: true; placeholderText: "Search installed apps"
                          onTextChanged: appPicker.q = text.trim().toLowerCase() }
            ListView {
                id: plv
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: appPicker.list
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    required property var modelData
                    readonly property bool on: !!appPicker.picked[modelData.target]
                    width: plv.width; height: 56; radius: 12
                    color: on ? alpha(th.green, 0.10) : pm2.containsMouse ? th.hover : "transparent"
                    Image { x: 10; width: 32; height: 32; anchors.verticalCenter: parent.verticalCenter; sourceSize: Qt.size(64, 64)
                            source: "image://appicon/" + encodeURIComponent(modelData.icon) }
                    Column { x: 54; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 100; spacing: 2
                        Text { text: modelData.name; color: th.text; font.pixelSize: 14; elide: Text.ElideRight; width: parent.width }
                        Text { text: modelData.target.indexOf("flatpak:") === 0 ? "Flatpak" : modelData.target; color: th.faint; font.pixelSize: 11
                               elide: Text.ElideMiddle; width: parent.width } }
                    Rectangle { anchors.right: parent.right; anchors.rightMargin: 14; anchors.verticalCenter: parent.verticalCenter
                                width: 22; height: 22; radius: 7; color: parent.on ? th.green : "transparent"
                                border.color: parent.on ? th.green : th.faint; border.width: 2
                                Icon { visible: parent.parent.on; anchors.centerIn: parent; name: "check"; tint: "#06240f"; width: 14; height: 14 } }
                    MouseArea { id: pm2; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: { var p = Object.assign({}, appPicker.picked); p[modelData.target] = !p[modelData.target]; appPicker.picked = p } }
                }
                Text { visible: plv.count === 0; anchors.centerIn: parent; text: "No apps found"; color: th.muted }
            }
            Pill {
                Layout.fillWidth: true
                h: 50
                enabled2: appPicker.count > 0
                icon: "plus"
                text: appPicker.count > 0 ? "Add " + appPicker.count + (appPicker.count === 1 ? " app" : " apps") : "Select apps"
                onClicked: {
                    var ts = Object.keys(appPicker.picked).filter(function (k) { return appPicker.picked[k] })
                    appPicker.close()
                    var i = 0
                    function next() {
                        if (i >= ts.length) { toast(ts.length + (ts.length === 1 ? " app added" : " apps added"), false); return }
                        act("app_add", { value: ts[i++] }, "", next)
                    }
                    next()
                }
            }
        }
    }

    Sheet {
        id: devicesPopup
        height: Math.min(win.height * 0.8, devCol.implicitHeight + 32)
        property string acct: ""
        property bool forLogin: false
        property var devs: []
        property bool loading: false
        property bool removed: false
        function openFor(a, login) { acct = a; forLogin = login; removed = false; open(); load() }
        function load() {
            loading = true
            rpc("devices", acct ? { account: acct } : {}, function (r) { loading = false; devs = r.ok ? r.data : []; if (!r.ok) toast(r.out, true) })
        }
        onClosed: if (forLogin && removed) toast("Device removed. Log in again.", false)
        ColumnLayout {
            id: devCol
            anchors.fill: parent
            anchors.margins: 16
            spacing: 10
            RowLayout {
                Layout.fillWidth: true
                Text { text: "Devices"; color: th.text; font.pixelSize: 18; font.weight: Font.DemiBold }
                Item { Layout.fillWidth: true }
                IconButton { icon: "x"; onClicked: devicesPopup.close() }
            }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: th.muted; font.pixelSize: 13
                   text: devicesPopup.forLogin ? "This account already has 5 devices. Remove one to log in on this computer."
                         : devicesPopup.devs.length + " of 5 device slots used." }
            Spinner { visible: devicesPopup.loading; Layout.alignment: Qt.AlignHCenter; tint: th.muted }
            Repeater {
                model: devicesPopup.devs
                Rectangle {
                    required property var modelData
                    readonly property bool me: st && modelData.id === st.device_id
                    Layout.fillWidth: true
                    Layout.preferredHeight: 58; radius: 12; color: th.surface2
                    Rectangle { x: 12; width: 34; height: 34; radius: 10; anchors.verticalCenter: parent.verticalCenter
                                color: parent.me ? alpha(th.green, 0.15) : th.hover
                                Icon { anchors.centerIn: parent; name: "laptop"; width: 18; height: 18; tint: parent.parent.me ? th.green : th.muted } }
                    Column { x: 58; anchors.verticalCenter: parent.verticalCenter; spacing: 2
                        Text { text: modelData.name + (parent.parent.me ? "  (this computer)" : ""); color: th.text; font.pixelSize: 14 }
                        Text { text: "Added " + (modelData.created || "").slice(0, 10); color: th.faint; font.pixelSize: 11 } }
                    Pill { visible: !parent.me; anchors.right: parent.right; anchors.rightMargin: 10; anchors.verticalCenter: parent.verticalCenter
                           h: 34; kind: "danger"; text: "Remove"
                           onClicked: rpc("revoke", devicesPopup.acct ? { account: devicesPopup.acct, id: modelData.id } : { id: modelData.id }, function (r) {
                               if (!r.ok) { toast(r.out, true); return }
                               devicesPopup.removed = true
                               toast(modelData.name + " removed", false)
                               devicesPopup.load()
                           }) }
                }
            }
        }
    }

    Sheet {
        id: confirmLogout
        height: lcol.implicitHeight + 40
        ColumnLayout {
            id: lcol
            anchors.fill: parent
            anchors.margins: 20
            spacing: 12
            Text { text: "Log out?"; color: th.text; font.pixelSize: 18; font.weight: Font.DemiBold }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: th.muted; font.pixelSize: 13
                   text: "This disconnects the VPN and removes this computer from your Mullvad account." }
            RowLayout {
                Layout.fillWidth: true; Layout.topMargin: 6; spacing: 10
                Pill { Layout.fillWidth: true; h: 46; kind: "ghost"; text: "Cancel"; onClicked: confirmLogout.close() }
                Pill { Layout.fillWidth: true; h: 46; kind: "danger"; icon: "logout"; text: "Log out"
                       onClicked: { confirmLogout.close(); act("logout", {}, "Logged out", function () { relays = []; tree = []; account = null }) } }
            }
        }
    }
}
