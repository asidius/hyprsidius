import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import qs.Commons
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

  function label(ws, shown) {
    var key = ws.name === "gaming" ? "gaming" : String(ws.id)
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
        text: root.label(modelData, shown)
        // the current one takes the accent colour, since its symbol stays
        active: shown && text !== "󱓻"
        opacity: shown || modelData.toplevels.values.length > 0 ? 1 : 0.5
        horizontalMargin: 6
        verticalPadding: 6
        fixedWidth: root.vertical ? root.barSize : Style.space(20)
        fixedHeight: root.barSize
        onPressed: function() {
          Hyprland.dispatch("hl.dsp.focus({ workspace = \"" + (modelData.name === "gaming" ? "name:gaming" : modelData.id) + "\" })")
        }
      }
    }
  }
}
