import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// Written by Hyprsidius. Each bar lists only the workspaces on its own monitor, out of 1-5 and gaming.
BarWidget {
  id: root
  moduleName: "hyprsidius.workspaces"

  readonly property var monitor: {
    var window = root.QsWindow.window
    var screen = window ? window.screen : null
    return screen ? Hyprland.monitorFor(screen) : Hyprland.focusedMonitor
  }

  // Symbols picked on Hyprsidius's Workspaces page. A blank one follows the style.
  property var symbols: ({})
  readonly property var styles: ({
    japanese: ["一", "二", "三", "四", "五"],
    roman: ["I", "II", "III", "IV", "V"],
    dots: ["•", "•", "•", "•", "•"]
  })

  function readSymbols(text) {
    try { root.symbols = JSON.parse(text).bar_symbols || ({}) } catch (e) { root.symbols = ({}) }
  }

  // Looks of the three states, from the same page. Current is red until another is picked; the other two follow the theme.
  readonly property string mark: root.symbols.mark || "filled"
  readonly property color currentColour: root.symbols.current || "#d9452f"
  readonly property color busyColour: root.symbols.busy || (root.bar ? root.bar.barForeground : Commons.Color.foreground)
  readonly property color emptyColour: root.symbols.empty || (root.bar ? root.bar.barForeground : Commons.Color.foreground)
  readonly property real emptyOpacity: (root.symbols.empty_brightness || 35) / 100
  readonly property bool dot: root.symbols.dot !== false

  // black or white, whichever reads on the filled box
  function inkOn(c) { return (0.299 * c.r + 0.587 * c.g + 0.114 * c.b) > 0.55 ? "#101010" : "#f4f1ea" }

  // Custom look switched off: behave like Omarchy's widget.
  readonly property bool plain: root.symbols.on === false

  // Omarchy marks the current workspace with its layout: square tiles, circle scrolls, triangle floats.
  property string activeMode: "dwindle"
  readonly property int activeId: root.monitor && root.monitor.activeWorkspace ? root.monitor.activeWorkspace.id : -1
  onActiveIdChanged: root.refresh()
  Component.onCompleted: root.refresh()

  function refresh() {
    if (root.activeId === -1 || modeProc.running) return
    modeProc.command = ["omarchy-hyprland-workspace-layout-current", String(root.activeId)]
    modeProc.running = true
  }

  Process {
    id: modeProc
    property int asked: -1
    onStarted: asked = root.activeId
    stdout: StdioCollector { onStreamFinished: if (text.trim()) root.activeMode = text.trim() }
    // the workspace changed while we were asking
    onExited: if (asked !== root.activeId) Qt.callLater(root.refresh)
  }

  // Super + L asks Omarchy's widget to re-read the layout; ours stands in for it.
  ShellIpc {
    target: "omarchy.workspaces"

    function refresh(): void { root.broadcast("refresh") }
  }

  function focusWorkspace(ws) {
    Hyprland.dispatch("hl.dsp.focus({ workspace = \"" + (ws.name === "gaming" ? "name:gaming" : ws.id) + "\" })")
  }

  function cycleLayout() {
    if (!root.bar) return
    var command = "omarchy-hyprland-workspace-layout-toggle"
    if (root.monitor && !root.monitor.focused) {
      command = "hyprctl dispatch " + Util.shellQuote("hl.dsp.focus({ monitor = \"" + root.monitor.name + "\" })") + " >/dev/null && " + command
    }
    root.bar.run(command)
  }

  property real wheelAccumulator: 0

  function scrollWorkspaces(delta) {
    var wheel = Util.wheelSteps(root.wheelAccumulator, delta)
    root.wheelAccumulator = wheel.remainder
    if (wheel.steps === 0) return
    var index = root.mine.findIndex(w => w.id === root.activeId)
    if (index === -1) return
    var target = Util.clamp(index - wheel.steps, 0, root.mine.length - 1)
    if (target !== index) root.focusWorkspace(root.mine[target])
  }

  function label(ws, shown) {
    var key = ws.name === "gaming" ? "gaming" : String(ws.id)
    if (root.plain) {
      if (shown) return root.activeMode === "scrolling" ? "󰝥" : root.activeMode === "floating" ? "󰔶" : "󱓻"
      return key === "gaming" ? "\udb80\udeb4" : key
    }
    var own = (root.symbols.custom || {})[key]
    if (own) return own
    if (key === "gaming") return "\udb80\udeb4"
    var set = root.styles[root.symbols.style]
    if (set) return set[ws.id - 1]
    return shown ? "󱓻" : key
  }

  FileView {
    path: (Quickshell.env("XDG_CONFIG_HOME") || Quickshell.env("HOME") + "/.config") + "/hyprsidius/sizes.json"
    watchChanges: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: root.readSymbols(text())
    onLoadFailed: root.readSymbols("")
  }

  readonly property var mine: {
    var out = []
    var all = Hyprland.workspaces.values
    for (var i = 0; i < all.length; i++) {
      var w = all[i]
      if (!w.monitor || !root.monitor || w.monitor.name !== root.monitor.name) continue
      if ((w.id >= 1 && w.id <= 5) || w.name === "gaming") out.push(w)
    }
    out.sort(function(a, b) { return (a.id > 0 ? a.id : 99) - (b.id > 0 ? b.id : 99) })
    return out
  }

  Connections {
    target: Hyprland
    function onRawEvent(event) {
      var name = event ? String(event.name) : ""
      if (name === "configreloaded") root.refresh()
      if (name === "workspacev2" || name === "moveworkspacev2" || name === "createworkspacev2" || name === "destroyworkspacev2") {
        Hyprland.refreshMonitors()
        Hyprland.refreshWorkspaces()
      }
    }
  }

  readonly property real trailingGap: root.vertical ? 0 : Style.spaceReal(1.5)
  implicitWidth: grid.implicitWidth + trailingGap
  implicitHeight: grid.implicitHeight

  GridLayout {
    id: grid
    anchors.fill: parent
    anchors.rightMargin: root.trailingGap
    columns: root.vertical ? 1 : Math.max(1, root.mine.length)
    columnSpacing: root.vertical ? 0 : Style.space(1)
    rowSpacing: root.vertical ? Style.space(2) : 0

    Repeater {
      model: root.mine

      WidgetButton {
        required property var modelData
        readonly property bool shown: root.monitor !== null && root.monitor.activeWorkspace !== null && root.monitor.activeWorkspace.id === modelData.id

        bar: root.bar
        readonly property bool occupied: modelData.toplevels.values.length > 0

        text: root.label(modelData, shown)
        useActiveColor: false
        foreground: root.plain ? (root.bar ? root.bar.barForeground : Commons.Color.foreground)
                    : shown ? (root.mark === "filled" ? root.inkOn(root.currentColour) : root.currentColour)
                    : occupied ? root.busyColour : root.emptyColour
        opacity: shown || occupied ? 1 : root.plain ? 0.5 : root.emptyOpacity

        // the current workspace's box or line, behind the symbol
        Rectangle {
          z: -1
          anchors.centerIn: parent
          visible: !root.plain && parent.shown && (root.mark === "filled" || root.mark === "outline")
          width: Style.space(18)
          height: Style.space(18)
          radius: Style.space(3)
          color: root.mark === "filled" ? root.currentColour : "transparent"
          border.width: root.mark === "outline" ? 1 : 0
          border.color: root.currentColour
        }
        Rectangle {
          anchors.horizontalCenter: parent.horizontalCenter
          anchors.verticalCenter: parent.verticalCenter
          anchors.verticalCenterOffset: Style.space(10)
          readonly property bool line: parent.shown && root.mark === "underline"
          readonly property bool busyDot: !parent.shown && parent.occupied && root.dot
          visible: !root.plain && (line || busyDot)
          width: line ? Style.space(14) : Style.space(3)
          height: line ? Style.space(2) : Style.space(3)
          radius: height / 2
          color: line ? root.currentColour : root.busyColour
        }
        horizontalMargin: 6
        verticalPadding: 6
        fixedWidth: root.vertical ? root.barSize : Style.space(20)
        fixedHeight: root.barSize
        onPressed: function() {
          if (shown && root.plain) root.cycleLayout()
          else root.focusWorkspace(modelData)
        }
        onWheelMoved: function(delta) { root.scrollWorkspaces(delta) }
      }
    }
  }
}
