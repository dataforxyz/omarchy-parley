import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons as Commons
import "parley" as Parley
import "parley/ui/Data.js" as Data

ShellRoot {
  id: scene
  readonly property string name: Quickshell.env("PARLEY_SCENE")

  Parley.Service {
    id: backend
    shell: QtObject {
      readonly property string pluginId: "dataforxyz.parley"
      property var entry: ({custom: 42})
      function updateEntryInline(id, values) {
        if (id !== pluginId || values.custom !== 42) return false
        entry = values
        return true
      }
    }
  }
  // A parentless Qt Quick item cannot become visible again after hiding.
  Item { id: barHost }
  Parley.BarWidget {
    id: indicator
    parent: barHost
    settings: backend.shell.entry
    bar: QtObject {
      readonly property bool vertical: false
      readonly property int barSize: 26
      readonly property bool foregroundAnimationEnabled: false
      readonly property string fontFamily: Commons.Style.font.family
      property bool transparent: false
      readonly property color barForeground: transparent ? Commons.Color.background : Commons.Color.foreground
      readonly property color background: Commons.Color.background
      readonly property color urgent: Commons.Color.urgent
      readonly property QtObject shell: QtObject {
        function serviceFor(id) { return backend }
      }
      function hideTooltip(item) {}
    }
  }
  Parley.Window {
    id: panel
    service: backend
    Component.onCompleted: open(JSON.stringify({action: ["first", "empty", "history", "archive", "speakers", "named"].includes(scene.name) ? "open" : "start"}))
  }
  function panes(item, result) {
    if (!item) return
    if (item.stream && item.following !== undefined && item.visible) {
      const view = item.children.find(child => child.contentY !== undefined)
      const index = view.indexAt(1, view.contentY + 1)
      const row = view.itemAtIndex(index)
      const pos = item.mapToItem(panel.workspace, 0, 0)
      const top = view.mapToItem(panel.workspace, 0, 0)
      result.push({x: pos.x, y: pos.y, width: item.width, height: item.height, top: top.y,
        following: item.following, index: index, offset: row ? row.y - view.contentY : 0,
        words: row ? row.words : "", language: item.language, selected: item.selected, last: item.last, first: item.first, end: view.atYEnd})
      return
    }
    for (let child of item.children || []) panes(child, result)
  }
  function controls(item, result) {
    if (!item || !item.visible) return
    if (item.hint !== undefined) {
      const point = item.mapToItem(panel.workspace, item.width / 2, item.height / 2)
      result.push({name: item.kind || item.hint || item.label, x: point.x, y: point.y,
                   description: item.Accessible.description, checked: item.Accessible.checked,
                   active: item.active, label: item.label, enabled: item.enabled, focused: item.activeFocus})
    }
    for (let child of item.children || []) controls(child, result)
  }

  function labels(item, result, truncatedOnly) {
    if (!item || !item.visible) return
    if (item.textFormat === Text.PlainText && item.text && (!truncatedOnly || item.truncated)) result.push(item.text)
    for (let child of item.children || []) labels(child, result, truncatedOnly)
  }

  // A private local probe avoids starting an entire Qt client to read each
  // assertion. All clicks, wheel gestures and key presses still go through sway.
  SocketServer {
    id: probe
    active: true
    path: Quickshell.env("PARLEY_TEST_HOME") + "/probe.sock"
    handler: Socket {
      id: client
      parser: SplitParser {
        onRead: command => {
          if (command === "labels" || command === "truncated") {
            const text = []
            scene.labels(panel.workspace.Window.window.contentItem, text, command === "truncated")
            client.write(JSON.stringify(text) + "\n")
            client.flush()
            client.connected = false
            return
          }
          if (command[0] === "{") backend.receive(command)
          if (command === "clearCopy") Quickshell.clipboardText = "Cleared"
          if (command === "again") panel.open('{"action":"start"}')
          if (command === "open") panel.open("{}")
          if (command === "settings") panel.open('{"action":"settings"}')
          if (command === "toggle") panel.workspace.Window.window.activeFocusItem.Accessible.toggleAction()
          if (command === "clearBar") indicator.bar.transparent = true
          if (command === "removeBar") indicator.bar = null
          if (command === "update") probe.update()
          client.write((command === "tools" ? probe.tools() : probe.read()) + "\n")
          client.flush()
          client.connected = false
        }
      }
    }
    function read() {
      const state = []
      scene.panes(panel.workspace, state)
      let view = panel.workspace && panel.workspace.Window.window.activeFocusItem
      while (view && view.atYEnd === undefined) view = view.parent
      return JSON.stringify({phase: backend.phase, busy: backend.busy, loaded: !!panel.workspace,
        viewEnd: view && view.atYEnd,
        count: backend.live.source.count, notes: backend.live.notes.count,
        problem: backend.problem, notice: backend.notice, settings: backend.settings,
        saving: backend.writing || Object.keys(backend.dirty).length > 0,
        setup: panel.workspace && panel.workspace.setup, page: panel.workspace && panel.workspace.page, fetching: backend.fetching,
        history: backend.sessions.length, panes: state, safe: Data.neutral("<img a='a'>"),
        installed: backend.engine && backend.engine.available === null, progress: backend.localModels.downloaded,
        pending: backend.live.source.pending.size, barTip: indicator.children[0].tooltipText,
        icon: indicator.visible, color: String(indicator.children[0].foreground), glyph: indicator.children[0].text,
        testing: backend.audioCheck.running, level: backend.audioCheck.level,
        recording: backend.savingAudio, identifying: backend.speakers.running, fraction: backend.speakers.fraction,
        downloading: backend.speakerModels.running, identified: backend.archive.identified,
        available: backend.speakerModels.ready, audio: backend.archive.audio,
        installing: backend.localModels.running})
    }
    function tools() {
      const buttons = []
      scene.controls(panel.workspace.Window.window.contentItem, buttons)
      return JSON.stringify(buttons)
    }
    function update() {
      const count = backend.live.source.count
      for (let i = 0; i < 20; ++i) {
        backend.receive(JSON.stringify({v:1, type:"partial", side:"source", track:"them",
                        t:1, text:"Sentence ".repeat(i+1), seg: count * 2 - 1}))
      }
    }
  }
}
