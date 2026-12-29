import QtQuick
import Quickshell.Io
import qs.Commons as Commons

Item {
  id: prefs
  required property var shell
  // Every monitor gets its own widget. Their settings stay live even when
  // the shell's public layout snapshot lags behind an inline update.
  property var widgets: []
  readonly property var entry: widgets.length && widgets[0] ? widgets[0].settings : null
  readonly property bool shown: !!entry && entry.showIcon !== false
  readonly property bool colored: !entry || entry.statusColors !== false
  property bool failed: false
  onEntryChanged: failed = false

  function change(values) {
    // The host replaces all inline options. Preserve unrelated settings and placement.
    failed = !shell || !entry || !shell.updateEntryInline(shell.pluginId, Object.assign({}, entry, values))
  }

  // The shell exports accent and urgent, but not the theme's green.
  FileView {
    id: palette
    path: Commons.Color.currentThemePath + "/colors.toml"
    printErrors: false
    onLoaded: {
      const match = text().match(/^\s*(?:green|color2)\s*=\s*["']?(#[\da-f]{6})\b/im)
      prefs.green = match ? match[1] : ""
    }
    onLoadFailed: prefs.green = ""
  }
  Connections {
    target: Commons.Color
    function onShellValuesChanged() { palette.reload() }
  }
  property string green: ""

  function colorFor(phase, ink, background, transparent = false) {
    if (!colored) return ink
    const value = phase === "recording" || phase === "error" ? Commons.Color.urgent
        : phase === "reconnecting" ? Commons.Color.warning
        : phase === "listening" && green ? Qt.color(green) : Commons.Color.accent
    const a = Commons.Util.luminance(value) + 0.05
    // On a clear bar only the host knows the wallpaper. Follow the light
    // or dark text it selected when the palette points the other way.
    if (transparent) {
      const text = Commons.Util.luminance(ink) + 0.05
      const readable = text < 0.23 ? a <= text * 1.5 : a >= text / 1.5
      return readable ? value : Commons.Util.mix(value, ink, 0.65)
    }
    const b = Commons.Util.luminance(background) + 0.05
    return Math.max(a, b) >= Math.min(a, b) * 3 ? value : Commons.Util.mix(value, ink, 0.55)
  }
}
