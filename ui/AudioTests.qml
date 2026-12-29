import QtQuick
import QtQuick.Layouts
import qs.Commons

ColumnLayout {
  id: tests
  required property var dialog
  readonly property var check: dialog.service.audioCheck
  readonly property var tr: dialog.tr
  property bool replay: false
  onVisibleChanged: replay = false
  Connections {
    target: tests.check
    function onFinished() { if (tests.check.kind === "mic") tests.replay = false }
  }
  spacing: dialog.gap

  Label {
    Layout.fillWidth: true
    wrapMode: Text.Wrap
    text: tests.tr.t(tests.dialog.service.busy ? "audio.captions" :
        tests.check.running && tests.dialog.service.notice === "audio.stopFirst" ? "audio.stopFirst" : "audio.private")
    color: tests.dialog.desk.accent
  }

  component Check: GridLayout {
    id: row
    required property string kind
    required property string icon
    readonly property bool running: tests.check.running && tests.check.kind === kind
    readonly property string result: tests.check.results[kind] || ""
    readonly property string message: {
      if (running) return tests.check.playing ? "playing" : kind + ".active"
      if (result === "played" && kind === "mic") return "replayed"
      if (result === "quiet") return kind + ".quiet"
      return result || kind + ".hint"
    }
    columns: tests.dialog.narrow ? 2 : 3
    columnSpacing: Style.space(10)
    rowSpacing: tests.dialog.shortForm ? 0 : Style.space(2)
    Label {
      visible: !tests.dialog.narrow
      Layout.rowSpan: 3
      text: row.icon
      font.pixelSize: Style.font.icon
      color: row.running ? tests.dialog.desk.accent : tests.dialog.desk.ink
      Accessible.ignored: true
    }
    Label {
      Layout.fillWidth: true
      Layout.minimumWidth: 0
      wrapMode: Text.Wrap
      text: tests.tr.t(row.kind === "mic" ? "microphone" : "audio." + row.kind)
      font.bold: true
    }
    Tool {
      Layout.rowSpan: tests.dialog.narrow ? 1 : 3
      Layout.maximumWidth: tests.width / 2
      fontSize: tests.dialog.narrow ? Style.font.bodySmall : Style.font.body
      label: tests.tr.t(row.running ? "cancel" : "audio." + row.kind + ".button")
      Accessible.description: info.text
      active: row.running
      bordered: true
      enabled: !tests.dialog.service.busy && (!tests.check.running || row.running)
      onClicked: row.running ? tests.check.cancel() : tests.check.test(row.kind, row.kind === "mic" && tests.replay)
    }
    Label {
      id: info
      Layout.columnSpan: tests.dialog.narrow ? 2 : 1
      Layout.fillWidth: true
      text: tests.tr.t("audio." + row.message)
      wrapMode: Text.Wrap
      font.pixelSize: Style.font.bodySmall
      color: row.running || ["detected", "played"].includes(row.result) ? tests.dialog.desk.accent : tests.dialog.desk.ink
    }
    Rectangle {
      visible: row.running && !tests.check.playing && row.kind !== "speakers"
      Layout.columnSpan: tests.dialog.narrow ? 2 : 1
      Layout.fillWidth: true
      implicitHeight: Style.space(5)
      color: Util.alpha(tests.dialog.desk.ink, 0.2)
      Rectangle {
        height: parent.height
        width: parent.width * tests.check.level
        color: tests.dialog.desk.accent
        Behavior on width { NumberAnimation { duration: Style.duration(90); easing.type: Easing.OutCubic } }
      }
    }
  }

  Check { kind: "output"; icon: "󰍹" }
  Rule { Layout.fillWidth: true }
  Check { kind: "mic"; icon: "󰍬" }
  CheckTool {
    Layout.leftMargin: tests.dialog.narrow ? 0 : Style.space(22)
    Layout.minimumWidth: 0
    Layout.fillWidth: tests.dialog.narrow
    label: tests.tr.t("audio.replay")
    selected: tests.replay
    iconText: selected ? "󰄲" : "󰄱"
    enabled: !tests.dialog.service.busy && !tests.check.running
    onClicked: tests.replay = !tests.replay
  }
  Rule { Layout.fillWidth: true }
  Check { kind: "speakers"; icon: "󰓃" }
}
